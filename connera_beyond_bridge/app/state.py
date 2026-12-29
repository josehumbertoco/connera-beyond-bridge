"""Decide que valor se publica en cada momento (dia, noche, sin datos)."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime

log = logging.getLogger("estado")

# Sin codigo de falla conocido, se vigila el sintoma: paneles con voltaje y 0 W
# durante ~40 min. El margen evita avisos al amanecer y al anochecer.
IDLE_READINGS = 4

LIVE, NIGHT, STALE, OFFLINE, WAITING = "live", "night", "stale", "offline", "waiting"


class State:
    def __init__(self, path: str, stale_s: float = 1500, night_power_w: float = 150,
                 night_max_s: float = 15 * 3600, price: float = 0.0,
                 idle_volts: float = 150):
        self.path, self.stale_s = path, stale_s
        self.night_power_w, self.night_max_s, self.price = night_power_w, night_max_s, price
        self.idle_volts = idle_volts
        self.reading: dict = {}
        self.at: float | None = None          # hora (epoch) de la ultima lectura
        self.carry: float | None = None       # energia de ayer aun reportada hoy
        self.lower_totals = 0
        self.idle = 0                         # lecturas seguidas con sol y sin potencia
        self._load()

    def _load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.reading, self.at = dict(saved["reading"]), float(saved["at"])
            self.carry = saved.get("carry")
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log.warning("No pude leer el estado guardado: %s", exc)

    def _save(self) -> None:
        try:
            tmp = f"{self.path}.tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"reading": self.reading, "at": self.at, "carry": self.carry}, fh)
            os.replace(tmp, self.path)
        except OSError as exc:
            log.warning("No pude guardar el estado: %s", exc)

    @staticmethod
    def _day(ts: float):
        return datetime.fromtimestamp(ts).date()

    def update(self, reading: dict, now: float) -> None:
        old = self.reading
        if old and self.at is not None:
            if self._day(self.at) != self._day(now):
                self.carry = old["energy_today_kwh"] or None
            # El contador total nunca debe bajar: HA lo tomaria como un reinicio.
            if reading["energy_total_kwh"] < old["energy_total_kwh"]:
                self.lower_totals += 1
                if self.lower_totals < 6:
                    log.warning("Energia total menor que la anterior (%s < %s); la ignoro",
                                reading["energy_total_kwh"], old["energy_total_kwh"])
                    reading = {**reading, "energy_total_kwh": old["energy_total_kwh"]}
            else:
                self.lower_totals = 0
            if reading["status_raw"] != old.get("status_raw"):
                log.warning("Cambiaron los campos de estado sin identificar: %s -> %s",
                            old.get("status_raw"), reading["status_raw"])
        if self.carry is not None and reading["energy_today_kwh"] != self.carry:
            self.carry = None
        volts = max(v for k, v in reading.items() if k.startswith("mppt") and k.endswith("voltage"))
        idle = reading["ac_power_total"] <= 0 and volts >= self.idle_volts
        self.idle = self.idle + 1 if idle else 0
        if self.idle == IDLE_READINGS:
            log.warning("Hay voltaje en los paneles (%.0f V) pero el inversor no genera", volts)
        self.reading, self.at = reading, now
        self._save()

    def mode(self, now: float, link_up_s: float) -> str:
        if self.at is None:
            return STALE if link_up_s > self.stale_s else WAITING
        age = now - self.at
        if age <= self.stale_s:
            return LIVE
        if link_up_s > self.stale_s:
            return STALE  # el modulo responde pero no llegan lecturas
        if self.reading["ac_power_total"] < self.night_power_w and age <= self.night_max_s:
            return NIGHT  # se apago con poca potencia: anochecer normal
        return OFFLINE

    def values(self, now: float, mode: str) -> dict:
        """Valores a publicar. Las claves ausentes no se publican."""
        out: dict = {
            "inverter_online": "ON" if mode == LIVE else "OFF",
            "data_stale": "ON" if mode in (STALE, OFFLINE) else "OFF",
            "production_problem": "ON" if mode == LIVE and self.idle >= IDLE_READINGS else "OFF",
            # HA interpreta "None" como desconocido: el campo de alarma del
            # protocolo local aun no esta identificado.
            "alarm_active": "None",
        }
        if self.at is None:
            return out
        r = {k: v for k, v in self.reading.items() if not k.startswith("_")}
        if mode == NIGHT:
            for key in r:
                if key.startswith(("ac_", "dc_", "mppt")) or key == "grid_frequency":
                    r[key] = 0
        if self._day(self.at) != self._day(now) or self.carry is not None:
            r["energy_today_kwh"] = 0
        if self.price:
            r["income_total"] = round(r["energy_total_kwh"] * self.price, 2)
        r["last_update"] = datetime.fromtimestamp(self.at).strftime("%Y-%m-%d %H:%M:%S")
        return {**r, **out}
