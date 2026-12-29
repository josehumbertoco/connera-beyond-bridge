"""Connera Beyond Bridge: inversor -> TCP local -> MQTT -> Home Assistant."""

from __future__ import annotations

import json
import logging
import os
import signal
import time
import urllib.request

from capture import Capture
from listener import Listener
from protocol import INTERVAL_PATH, LIVE_PATH, decode_live, interval_status
from publisher import Publisher
from state import State

log = logging.getLogger("bridge")
DATA = os.environ.get("DATA_DIR", "/data")


def load_options() -> dict:
    with open(os.path.join(DATA, "options.json"), encoding="utf-8") as fh:
        return json.load(fh)


def clean_host(raw: str | None) -> str:
    """Acepta IP o nombre, aunque se pegue como URL."""
    host = (raw or "").strip().split("://")[-1].split("/")[0]
    if not host or " " in host:
        raise SystemExit("Falta inverter_host: escribe la IP o el nombre del modulo WiFi del "
                         "inversor en la pestana Configuracion")
    return host.split(":")[0]


def broker(options: dict) -> dict:
    """Broker manual si se configuro; si no, el que anuncia Home Assistant."""
    if options.get("mqtt_host"):
        return {"host": options["mqtt_host"], "port": options.get("mqtt_port") or 1883,
                "username": options.get("mqtt_user"), "password": options.get("mqtt_password")}
    url = os.environ.get("SUPERVISOR_URL", "http://supervisor") + "/services/mqtt"
    request = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {os.environ.get('SUPERVISOR_TOKEN', '')}"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)["data"]


def main() -> None:
    options = load_options()
    logging.basicConfig(level=options.get("log_level", "info").upper(),
                        format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    host = clean_host(options.get("inverter_host"))
    listener = Listener(host, int(options.get("inverter_port", 8899)))
    state = State(os.path.join(DATA, "state.json"),
                  stale_s=60 * options.get("stale_minutes", 25),
                  price=float(options.get("price_per_kwh") or 0),
                  idle_volts=options.get("idle_voltage", 150))
    publisher = Publisher(lambda: broker(options), host, int(options.get("mppt_channels", 2)),
                          income=bool(options.get("price_per_kwh")))

    while running:
        try:
            publisher.start()
            break
        except (OSError, KeyError, ValueError) as exc:
            log.error("Aun no puedo obtener los datos del broker MQTT (%s); reintento en 15 s", exc)
            for _ in range(15):
                if running:
                    time.sleep(1)

    capture = Capture(os.environ.get("SHARE_DIR", "/share"))
    extra: dict[str, str] = {}
    last_mode, next_auth = None, 0.0
    while running:
        fresh = False
        for frame in listener.poll(1.0):
            capture.check(frame)
            if frame.path == LIVE_PATH:
                try:
                    reading = decode_live(frame)
                except ValueError as exc:
                    log.error("Lectura descartada: %s", exc)
                    continue
                state.update(reading, time.time())
                fresh = True
                log.info("Lectura: %.0f W CA, %.3f kWh hoy, %.1f kWh total",
                         reading["ac_power_total"], reading["energy_today_kwh"],
                         reading["energy_total_kwh"])
            elif frame.path == INTERVAL_PATH:
                status = interval_status(frame)
                if status is not None:
                    extra["interval_status_raw"] = status[:250]
            else:  # puede ser el reporte de alarmas: conviene conservarlo
                extra["unknown_frame"] = f"{frame.path} {frame.body.decode('latin-1')}"[:250]
                log.warning("Trama nueva, posible alarma: %s %r", frame.path, frame.body)

        if publisher.auth_failed.is_set() and time.monotonic() >= next_auth:
            next_auth = time.monotonic() + 60
            try:
                publisher.refresh_credentials()
            except (OSError, KeyError, ValueError) as exc:
                log.error("No pude renovar las credenciales MQTT: %s", exc)

        now = time.time()
        mode = state.mode(now, listener.up_for())
        if mode != last_mode:
            log.info("Estado del inversor: %s", mode)
            last_mode = mode
        values = state.values(now, mode)
        info = {k: v for k, v in state.reading.items() if k.startswith("_")}
        publisher.publish(values | extra, mode, info, refresh=fresh)

    listener.close()
    publisher.stop()
    log.info("Detenido")


if __name__ == "__main__":
    main()
