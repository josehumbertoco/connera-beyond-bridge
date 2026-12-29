"""Protocolo local del inversor Connera Beyond (modulo WiFi HF-LPB100, TCP 8899).

El inversor entrega al modulo peticiones HTTP completas. El modulo las copia a
cada cliente TCP conectado, asi que basta con escuchar. Este codigo nunca envia.

  /post_pvi_2.php  lectura completa (la unica que se usa para los sensores)
  /post_pvi_1.php  registro breve por intervalo (potencia x 200; no se usa)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

START = b"POST /"
MAX_BUFFER = 16384
_LENGTH = re.compile(rb"content-length:\s*(\d+)", re.IGNORECASE)

LIVE_PATH = "/post_pvi_2.php"
INTERVAL_PATH = "/post_pvi_1.php"


@dataclass(frozen=True)
class Frame:
    path: str
    body: bytes

    @property
    def fields(self) -> dict[str, str]:
        pairs = (p.partition("=") for p in self.body.decode("latin-1").split("&"))
        return {k: v for k, _, v in pairs if k}


@dataclass
class FrameBuffer:
    """Reconstruye peticiones a partir de un flujo TCP en pedazos."""

    data: bytes = b""
    last_rx: float = field(default=0.0)
    gap: float = 5.0

    def feed(self, chunk: bytes, now: float) -> list[Frame]:
        if self.data and now - self.last_rx > self.gap:
            self.data = b""  # quedo una trama a medias
        self.last_rx = now
        self.data = (self.data + chunk)[-MAX_BUFFER:]
        frames = []
        while (frame := self._next()) is not None:
            frames.append(frame)
        return frames

    def pending(self, now: float) -> bool:
        return START in self.data and now - self.last_rx <= self.gap

    def _next(self) -> Frame | None:
        while True:
            start = self.data.find(START)
            if start < 0:
                self.data = self.data[-(len(START) - 1):]
                return None
            self.data = self.data[start:]
            again = self.data.find(START, len(START))
            end = self.data.find(b"\r\n\r\n")
            if end < 0 or (0 < again < end):
                if again > 0:
                    self.data = self.data[again:]
                    continue
                return None
            match = _LENGTH.search(self.data, 0, end)
            if not match:
                self.data = self.data[len(START):]
                continue
            stop = end + 4 + int(match[1])
            if 0 < again < stop:  # la anterior llego cortada
                self.data = self.data[again:]
                continue
            if len(self.data) < stop:
                return None
            path = self.data[5:end].split(b" ", 1)[0].decode("latin-1")
            frame = Frame(path, self.data[end + 4:stop])
            self.data = self.data[stop:]
            return frame


def interval_status(frame: Frame) -> str | None:
    """Campos sin identificar del registro breve (hoy siempre en cero)."""
    parts = frame.fields.get("AC_INFO", "").split(",")
    return ",".join(parts[2:]) if len(parts) > 2 else None


def _ints(text: str) -> list[int]:
    return [int(v) for v in text.split(",")]


def decode_live(frame: Frame) -> dict:
    """Convierte una lectura completa. Lanza ValueError si no tiene la forma esperada."""
    f = frame.fields
    try:
        now_w, today = int(f["NOW_INFO"]), int(f["TODAY_INFO"])
        total, minutes = _ints(f["TOTAL_INFO"])[:2]
        dc, ac = _ints(f["DC_INFO"]), _ints(f["AC_INFO"])
    except (KeyError, ValueError) as exc:
        raise ValueError(f"lectura con formato desconocido: {exc!r}") from exc
    # Largo exacto: si faltara un campo, los demas se leerian corridos.
    if len(dc) not in (6, 9, 12) or len(ac) != 22:
        raise ValueError(f"cantidad de campos inesperada: DC={len(dc)} AC={len(ac)}")

    out: dict = {
        "ac_power_total": now_w / 10,
        "energy_today_kwh": today / 1000,
        "energy_total_kwh": total / 10,
        "operating_hours": minutes // 60,
        "internal_temp_c": ac[12],
        "status_raw": ",".join(str(v) for v in ac[13:]),
    }
    for i in range(len(dc) // 3):
        v, a, w = dc[3 * i:3 * i + 3]
        out[f"mppt{i + 1}_voltage"] = v / 10
        out[f"mppt{i + 1}_current"] = a / 100
        out[f"mppt{i + 1}_power"] = w / 10
    out["dc_power_total"] = round(sum(dc[2::3]) / 10, 1)
    for i in range(3):
        v, a, w, hz = ac[4 * i:4 * i + 4]
        out[f"ac_voltage_l{i + 1}"] = v / 10
        out[f"ac_current_l{i + 1}"] = a / 100
        out[f"ac_power_l{i + 1}"] = w / 10
        if i == 0:
            out["grid_frequency"] = hz / 100

    if not (0 <= out["ac_power_total"] <= 100000 and 0 <= out["ac_voltage_l1"] <= 600
            and 0 <= out["grid_frequency"] <= 70):
        raise ValueError(f"valores fuera de rango: {out}")
    firmware = f.get("FW_VER", "").split(",")
    out["_sw_version"] = firmware[1] if len(firmware) > 1 else None
    out["_model"] = f.get("PV_INFO", "").split(",")[0] or None
    return out
