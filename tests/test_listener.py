import threading
import time

import frames as F
import pytest
from fake_module import FakeModule
from listener import Listener


@pytest.mark.parametrize("clients", [5, 1])
def test_rotation(clients):
    """Con varios clientes no se pierde nada; con uno solo, a lo mas el hueco al reconectar."""
    mod = FakeModule(life=1.2, max_clients=clients)
    lis = Listener("127.0.0.1", mod.port, rotate=0.6, max_age=3, refused_s=0.05)
    if clients == 1:
        lis_try = lis._connect

        def quick():
            lis_try()
            lis._next_try = min(lis._next_try, time.monotonic() + 0.1)
        lis._connect = quick
    got, total = [], 40
    for _ in range(5):
        lis.poll(0.05)

    def feed():
        for i in range(total):
            mod.send(F.live(today=1000 + i))
            time.sleep(0.15)
    t = threading.Thread(target=feed)
    t.start()
    end = time.monotonic() + 9.5
    while time.monotonic() < end and len(got) < total:
        got += lis.poll(0.05)
    t.join()
    assert len({f.body for f in got}) == len(got)          # sin duplicados
    assert len(got) == total if clients == 5 else len(got) >= total - 14
    assert mod.accepted >= 4 and mod.received == b""       # roto conexiones y nunca envio
    assert lis.up_for() > 4
    lis.close()
    mod.close()


def test_module_off_and_back():
    mod = FakeModule(life=60)
    lis = Listener("127.0.0.1", mod.port, grace=0.2)
    lis.poll(0.05)
    lis.poll(0.05)
    assert lis.up_since is not None
    mod.close()
    for _ in range(12):
        lis.poll(0.05)
    assert lis.up_since is None and lis.up_for() == 0


def test_does_not_hammer_when_refused():
    mod = FakeModule(life=60, max_clients=0)
    lis = Listener("127.0.0.1", mod.port)
    calls, real = [], lis._connect
    lis._connect = lambda: (calls.append(1), real())
    end = time.monotonic() + 2.5
    while time.monotonic() < end:
        lis.poll(0.02)
    assert 2 <= len(calls) <= 4
    lis.close()
    mod.close()
