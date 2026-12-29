"""Conexion TCP de solo lectura con el modulo WiFi.

El modulo cierra cada conexion a los ~300 s. Para no perder lecturas se abre la
siguiente antes de soltar la actual; si no acepta dos a la vez, se reconecta en
cuanto cierre.
"""

from __future__ import annotations

import logging
import select
import socket
import time
from dataclasses import dataclass, field

from protocol import Frame, FrameBuffer

log = logging.getLogger("inversor")


@dataclass
class _Conn:
    sock: socket.socket
    opened: float
    buffer: FrameBuffer = field(default_factory=FrameBuffer)
    retire_at: float | None = None


class Listener:
    def __init__(self, host: str, port: int, rotate: float = 240, max_age: float = 330,
                 retry_max: float = 60, grace: float = 20,
                 refused_s: float = 5, clock=time.monotonic):
        self.host, self.port = host, port
        self.rotate, self.max_age = rotate, max_age
        self.retry_max, self.grace, self.clock = retry_max, grace, clock
        self.refused_s = refused_s
        self.conns: list[_Conn] = []
        self.up_since: float | None = None
        self._last_up = float("-inf")
        self._next_try = float("-inf")
        self._retry = 5.0
        self._seen: dict[tuple[str, bytes], float] = {}

    def _connect(self) -> None:
        try:
            sock = socket.create_connection((self.host, self.port), timeout=5)
            sock.setblocking(False)
        except OSError as exc:
            level = logging.INFO if not self.conns and self._retry == 5 else logging.DEBUG
            log.log(level, "Sin conexion con %s:%s (%s). Es normal de noche.",
                    self.host, self.port, exc)
            self._next_try = self.clock() + (15 if self.conns else self._retry)
            if not self.conns:
                self._retry = min(self._retry * 2, self.retry_max)
            return
        now = self.clock()
        for old in self.conns:
            old.retire_at = now + 2
        self.conns.append(_Conn(sock, now))
        self._retry, self._next_try = 5.0, now
        self._last_up = now
        if self.up_since is None:
            self.up_since = now
            log.info("Conectado a %s:%s (solo escucha)", self.host, self.port)

    def _drop(self, conn: _Conn) -> None:
        conn.sock.close()
        self.conns.remove(conn)

    def poll(self, timeout: float = 1.0) -> list[Frame]:
        """Espera hasta `timeout` segundos y devuelve las tramas nuevas."""
        now = self.clock()
        newest = max((c.opened for c in self.conns), default=None)
        if now >= self._next_try and (newest is None or now - newest >= self.rotate):
            self._connect()

        frames: list[Frame] = []
        if self.conns:
            ready, _, _ = select.select([c.sock for c in self.conns], [], [], timeout)
            now = self.clock()
            for conn in [c for c in self.conns if c.sock in ready]:
                try:
                    chunk = conn.sock.recv(4096)
                except BlockingIOError:
                    continue
                except OSError as exc:
                    log.debug("Conexion perdida: %s", exc)
                    chunk = b""
                if not chunk:
                    if now - conn.opened < self.refused_s:  # la rechazo: no insistir sin pausa
                        self._next_try = now + 1
                    self._drop(conn)
                    continue
                frames += [f for f in conn.buffer.feed(chunk, now) if self._is_new(f, now)]
        else:
            time.sleep(timeout)
            now = self.clock()

        for conn in list(self.conns):
            retired = conn.retire_at is not None and now >= conn.retire_at
            if (retired and not conn.buffer.pending(now)) or now - conn.opened > self.max_age:
                self._drop(conn)

        if self.conns:
            self._last_up = now
        elif self.up_since is not None and now - self._last_up > self.grace:
            self.up_since = None
            log.info("El modulo dejo de responder")
        return frames

    def _is_new(self, frame: Frame, now: float) -> bool:
        self._seen = {k: t for k, t in self._seen.items() if now - t < 120}
        key = (frame.path, frame.body)
        fresh = key not in self._seen
        self._seen.setdefault(key, now)
        return fresh

    def up_for(self) -> float:
        return 0.0 if self.up_since is None else self.clock() - self.up_since

    def close(self) -> None:
        for conn in list(self.conns):
            self._drop(conn)
