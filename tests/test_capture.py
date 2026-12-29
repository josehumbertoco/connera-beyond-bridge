import frames as F
from capture import Capture
from protocol import FrameBuffer


def one(raw):
    return FrameBuffer().feed(raw, 0)[0]


def test_only_new_things(tmp_path):
    c = Capture(str(tmp_path))
    assert c.check(one(F.LIVE_1)) and not c.check(one(F.LIVE_2))
    assert c.check(one(F.live(status="0,0,0,0,0,0,0,9,3")))
    assert c.check(one(F.INTERVAL)) and not c.check(one(F.INTERVAL))
    assert c.check(one(F.INTERVAL.replace(b"455858,0,0", b"455858,0,7")))
    assert c.check(one(F.make("/post_pvi_9.php", "A=1")))
    assert len((tmp_path / "connera_beyond/captura.log").read_text().splitlines()) == 5


def test_disk_error_is_not_fatal(tmp_path):
    (tmp_path / "x").write_text("")
    assert Capture(str(tmp_path / "x")).check(one(F.LIVE_1))
