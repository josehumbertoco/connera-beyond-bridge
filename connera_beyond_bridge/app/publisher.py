"""MQTT Discovery. Conserva los unique_id y topicos de la version 1.x."""

from __future__ import annotations

import json
import logging
import threading

import paho.mqtt.client as mqtt

from state import LIVE, NIGHT

log = logging.getLogger("mqtt")

BASE = "homeassistant"
NODE = "connera_beyond"
ROOT = "connera_beyond"
AVAIL_BRIDGE = f"{ROOT}/bridge/availability"
AVAIL_INSTANT = f"{ROOT}/instant/availability"
AVAIL_LIVE = f"{ROOT}/live/availability"
AVAIL_NEVER = f"{ROOT}/unsupported/availability"

BINARY = {"alarm_active", "data_stale", "inverter_online", "production_problem"}
DIAGNOSTIC = {"status_raw", "interval_status_raw", "unknown_frame", "inverter_online"}
COUNTERS = {"energy_today_kwh", "energy_total_kwh", "operating_hours", "income_total",
            "last_update", "status_raw", "interval_status_raw", "unknown_frame"}


def _class_of(key: str) -> dict:
    if key in ("energy_today_kwh", "energy_total_kwh"):
        return {"device_class": "energy", "unit_of_measurement": "kWh",
                "state_class": "total_increasing"}
    if key == "internal_temp_c":
        return {"device_class": "temperature", "unit_of_measurement": "°C",
                "state_class": "measurement"}
    if key == "grid_frequency":
        return {"device_class": "frequency", "unit_of_measurement": "Hz",
                "state_class": "measurement"}
    if key == "inverter_online":
        return {"device_class": "connectivity"}
    if key == "production_problem":
        return {"device_class": "problem"}
    for part, cls, unit in (("power", "power", "W"), ("voltage", "voltage", "V"),
                            ("current", "current", "A")):
        if part in key:
            return {"device_class": cls, "unit_of_measurement": unit,
                    "state_class": "measurement"}
    return {}


def topic(key: str, leaf: str) -> str:
    kind = "binary_sensor" if key in BINARY else "sensor"
    return f"{BASE}/{kind}/{NODE}/{key}/{leaf}"


def entity_keys(mppt_channels: int, income: bool) -> tuple[list[str], list[str]]:
    """(entidades con datos, entidades de la 1.x que ya no tienen fuente)"""
    keys = ["ac_power_total", "dc_power_total", "energy_today_kwh", "energy_total_kwh",
            "operating_hours", "internal_temp_c", "last_update",
            "grid_frequency", "alarm_active", "data_stale", "inverter_online",
            "production_problem", "status_raw", "interval_status_raw", "unknown_frame"]
    keys += [f"ac_{m}_l{i}" for i in (1, 2, 3) for m in ("power", "voltage", "current")]
    channel = [f"mppt{i}_{m}" for i in range(1, 5) for m in ("power", "voltage", "current")]
    cut = mppt_channels * 3
    orphans = ["wifi_strength"] + channel[cut:]
    (keys if income else orphans).append("income_total")
    return keys + channel[:cut], orphans


def discovery(key: str, supported: bool, host: str, info: dict) -> dict:
    avail = [AVAIL_BRIDGE]
    if not supported:
        avail.append(AVAIL_NEVER)
    elif key == "internal_temp_c":
        avail.append(AVAIL_LIVE)
    elif key not in COUNTERS and key not in BINARY:
        avail.append(AVAIL_INSTANT)
    payload = {
        "name": f"Connera {key}",
        "unique_id": f"connera_beyond_{key}",
        "state_topic": topic(key, "state"),
        "availability": [{"topic": t} for t in avail],
        "availability_mode": "all",
        "device": {
            "identifiers": ["connera_beyond"],
            "name": "Inversor Connera Beyond",
            "manufacturer": "Connera",
            "model": info.get("_model") or "Beyond",
            "configuration_url": f"http://{host}",
            **({"sw_version": info["_sw_version"]} if info.get("_sw_version") else {}),
        },
        **_class_of(key),
    }
    if key in BINARY:
        payload |= {"payload_on": "ON", "payload_off": "OFF"}
    if key in DIAGNOSTIC:
        payload["entity_category"] = "diagnostic"
    return payload


class Publisher:
    def __init__(self, credentials, host: str, mppt_channels: int, income: bool = False):
        self.credentials = credentials  # funcion que devuelve los datos del broker
        self.host = host
        self.keys, self.orphans = entity_keys(mppt_channels, income)
        self.connected = threading.Event()
        self.need_sync = threading.Event()
        self.auth_failed = threading.Event()
        self._sent: dict[str, str] = {}
        self._info: dict | None = None
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="connera_beyond_local")
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.will_set(AVAIL_BRIDGE, "offline", qos=1, retain=True)
        self.client.reconnect_delay_set(1, 60)

    def start(self) -> None:
        cfg = self.credentials()
        if cfg.get("username"):
            self.client.username_pw_set(cfg["username"], cfg.get("password") or None)
        if cfg.get("ssl"):
            self.client.tls_set()
        log.info("Conectando al broker %s:%s", cfg["host"], cfg["port"])
        self.client.connect_async(cfg["host"], int(cfg["port"]), keepalive=60)
        self.client.loop_start()

    def refresh_credentials(self) -> None:
        self.auth_failed.clear()
        cfg = self.credentials()
        self.client.username_pw_set(cfg.get("username"), cfg.get("password") or None)

    def _on_connect(self, _c, _u, _f, reason, _p=None) -> None:
        if reason.is_failure:
            log.error("El broker rechazo la conexion: %s", reason)
            self.auth_failed.set()
            return
        log.info("Conectado al broker")
        self.connected.set()
        self.need_sync.set()

    def _on_disconnect(self, _c, _u, _f, reason, _p=None) -> None:
        self.connected.clear()
        log.warning("Desconectado del broker: %s", reason)

    def _pub(self, where: str, payload: str, force: bool = False) -> None:
        if force or self._sent.get(where) != payload:
            self.client.publish(where, payload, qos=1, retain=True)
            self._sent[where] = payload

    def publish(self, values: dict, mode: str, info: dict, refresh: bool) -> None:
        """Publica lo que cambio; con `refresh` repite todos los estados."""
        if not self.connected.is_set():
            return
        if self.need_sync.is_set() or info != self._info:
            self.need_sync.clear()
            self._sent.clear()
            self._info = info
            self._pub(AVAIL_NEVER, "offline")
            for key in self.keys + self.orphans:
                doc = discovery(key, key in self.keys, self.host, info)
                self._pub(topic(key, "config"), json.dumps(doc, ensure_ascii=False))
        for key in self.keys:
            if key in values:
                self._pub(topic(key, "state"), str(values[key]), force=refresh)
        self._pub(AVAIL_INSTANT, "online" if mode in (LIVE, NIGHT) else "offline")
        self._pub(AVAIL_LIVE, "online" if mode == LIVE else "offline")
        self._pub(AVAIL_BRIDGE, "online")

    def stop(self) -> None:
        if self.connected.is_set():
            info = self.client.publish(AVAIL_BRIDGE, "offline", qos=1, retain=True)
            try:
                info.wait_for_publish(3)
            except (RuntimeError, ValueError):
                pass
        self.client.disconnect()
        self.client.loop_stop()
