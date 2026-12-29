"""Guarda las tramas con algo nuevo, para identificar despues los codigos de falla."""

from __future__ import annotations

import logging
import os
from datetime import datetime

from protocol import INTERVAL_PATH, LIVE_PATH, Frame, interval_status

log = logging.getLogger("captura")
MAX_BYTES = 1_000_000
MAX_SEEN = 500


class Capture:
    def __init__(self, share: str):
        self.path = os.path.join(share, "connera_beyond", "captura.log")
        self.seen: set[tuple] = set()

    @staticmethod
    def signature(frame: Frame) -> tuple:
        """Lo que distingue un reporte de otro sin contar las mediciones normales."""
        f = frame.fields
        shape = tuple((k, v.count(",")) for k, v in f.items())
        if frame.path == LIVE_PATH:
            return frame.path, shape, ",".join(f.get("AC_INFO", "").split(",")[13:])
        if frame.path == INTERVAL_PATH:
            return frame.path, shape, interval_status(frame)
        return frame.path, frame.body

    def check(self, frame: Frame) -> bool:
        sig = self.signature(frame)
        if sig in self.seen:
            return False
        if len(self.seen) >= MAX_SEEN:
            self.seen.clear()
        self.seen.add(sig)
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            if os.path.exists(self.path) and os.path.getsize(self.path) > MAX_BYTES:
                os.replace(self.path, self.path + ".1")
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {frame.path} "
                         f"{frame.body.decode('latin-1')}\n")
        except OSError as exc:
            log.warning("No pude guardar la captura: %s", exc)
        return True
