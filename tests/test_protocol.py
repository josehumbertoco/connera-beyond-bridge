import frames as F
import pytest
from protocol import FrameBuffer, decode_live


def test_real_sizes():
    assert len(F.LIVE_1) == 468 and len(F.INTERVAL) == 339


def test_values():
    r = decode_live(FrameBuffer().feed(F.LIVE_1, 0)[0])
    assert (r["ac_power_total"], r["energy_today_kwh"], r["energy_total_kwh"]) == (2370, 3.455, 42056)
    assert (r["ac_voltage_l1"], r["ac_current_l1"], r["grid_frequency"]) == (231.9, 10.02, 60.01)
    assert (r["mppt1_voltage"], r["mppt1_current"], r["mppt1_power"]) == (208.5, 6.16, 1284.3)
    assert (r["mppt2_voltage"], r["mppt2_current"], r["mppt2_power"]) == (212.7, 5.44, 1157)
    assert (r["internal_temp_c"], r["operating_hours"], r["dc_power_total"]) == (44, 24105, 2441.3)
    assert r["status_raw"] == "0,0,0,0,0,0,0,0,3" and r["_sw_version"] == "MX010201R"
    for i in (1, 2):
        assert r[f"mppt{i}_voltage"] * r[f"mppt{i}_current"] == pytest.approx(r[f"mppt{i}_power"], rel=.002)


@pytest.mark.parametrize("size", [1, 7, 100, 468, 5000])
def test_any_fragmentation(size):
    stream, buf, got = b"garbage" + F.LIVE_1 + F.INTERVAL + F.LIVE_2, FrameBuffer(), []
    for i in range(0, len(stream), size):
        got += buf.feed(stream[i:i + size], i / 1e4)
    assert [f.path for f in got] == ["/post_pvi_2.php", "/post_pvi_1.php", "/post_pvi_2.php"]


@pytest.mark.parametrize("cut", [3, 60, 200, 300, 460])
def test_recovers_from_truncated(cut):
    assert len(FrameBuffer().feed(F.LIVE_1[:cut] + F.LIVE_2, 0)) == 1
    buf = FrameBuffer()
    buf.feed(F.LIVE_1[:cut], 0)
    assert len(buf.feed(F.LIVE_2, 60)) == 1


@pytest.mark.parametrize("bad", [
    F.make("/post_pvi_2.php", "PV_ACCOUNT=admin"),
    F.live(now="-"), F.live(dc="1,2"), F.live(hz=9999), F.live(v="2319")],
    ids=["sin_datos", "guion", "dc_corto", "frecuencia", "falta_campo"])
def test_rejects_malformed(bad):
    with pytest.raises(ValueError):
        decode_live(FrameBuffer().feed(bad, 0)[0])
