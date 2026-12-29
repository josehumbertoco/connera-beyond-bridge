import select
import socket
import threading
import time


class FakeModule:
    """Imita al HF-LPB100: difunde el serial y cierra cada conexion a los `life` s."""

    def __init__(self, life=1.2, max_clients=5):
        self.life, self.max = life, max_clients
        self.srv = socket.create_server(("127.0.0.1", 0))
        self.port = self.srv.getsockname()[1]
        self.clients, self.received, self.accepted, self.closed = [], b"", 0, False
        self.lock = threading.Lock()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self.closed:
            try:
                ready, _, _ = select.select([self.srv], [], [], 0.02)
                if ready:
                    sock, _ = self.srv.accept()
                    if len(self.clients) >= self.max:
                        sock.close()
                    else:
                        self.accepted += 1
                        with self.lock:
                            self.clients.append((sock, time.monotonic()))
            except (OSError, ValueError):
                return
            with self.lock:
                for item in list(self.clients):
                    sock, born = item
                    sock.setblocking(False)
                    try:
                        data = sock.recv(100)
                        self.received += data
                        gone = not data
                    except BlockingIOError:
                        gone = False
                    except OSError:
                        gone = True
                    if gone or time.monotonic() - born > self.life:
                        sock.close()
                        self.clients.remove(item)

    def send(self, data, chunk=150):
        for i in range(0, len(data), chunk):
            with self.lock:
                for sock, _ in self.clients:
                    try:
                        sock.sendall(data[i:i + chunk])
                    except OSError:
                        pass
            time.sleep(0.01)

    def close(self):
        self.closed = True
        self.srv.close()
        with self.lock:
            for sock, _ in self.clients:
                sock.close()
            self.clients.clear()
