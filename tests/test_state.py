from datetime import datetime

import frames as F
from protocol import FrameBuffer, decode_live
from state import LIVE, NIGHT, OFFLINE, STALE, WAITING, State


def reading(**kw):
    return decode_live(FrameBuffer().feed(F.live(**kw), 0)[0])


def ts(d, h, m=0):
    return datetime(2026, 12, d, h, m).timestamp()


def make(tmp_path, **kw):
    return State(str(tmp_path / "s.json"), **kw)


def test_day_and_night(tmp_path):
    s = make(tmp_path, price=2.5)
    assert s.mode(ts(29, 7), 0) == WAITING and "ac_power_total" not in s.values(ts(29, 7), WAITING)
    s.update(reading(), ts(29, 10))
    v = s.values(ts(29, 10), s.mode(ts(29, 10), 9999))
    assert v["ac_power_total"] == 2370 and v["income_total"] == 105140 and v["alarm_active"] == "None"
    assert v["last_update"] == "2026-12-29 10:00:00"

    s.update(reading(now=40, today=20100), ts(29, 18))
    now = ts(29, 19)
    assert s.mode(now, 0) == NIGHT
    v = s.values(now, NIGHT)
    assert v["ac_power_total"] == v["mppt1_voltage"] == v["grid_frequency"] == 0
    assert v["energy_today_kwh"] == 20.1 and v["data_stale"] == "OFF" and v["inverter_online"] == "OFF"
    assert s.values(ts(30, 0, 1), NIGHT)["energy_today_kwh"] == 0
    assert s.mode(ts(30, 7, 14), 120) == NIGHT      # recien encendido, sin lectura aun
    assert s.mode(ts(30, 10), 0) == OFFLINE         # nunca volvio


def test_lost_while_generating(tmp_path):
    s = make(tmp_path)
    s.update(reading(), ts(29, 10))
    assert s.mode(ts(29, 10, 20), 0) == LIVE
    assert s.mode(ts(29, 10, 40), 0) == OFFLINE
    assert s.values(ts(29, 10, 40), OFFLINE)["data_stale"] == "ON"
    assert s.mode(ts(29, 10, 40), 2400) == STALE


def test_yesterday_energy_is_not_counted_again(tmp_path):
    s = make(tmp_path)
    s.update(reading(today=20100), ts(29, 18))
    s.update(reading(today=20100), ts(30, 7, 20))
    assert s.values(ts(30, 7, 20), LIVE)["energy_today_kwh"] == 0
    s.update(reading(today=5), ts(30, 7, 30))
    assert s.values(ts(30, 7, 30), LIVE)["energy_today_kwh"] == 0.005


def test_total_never_drops_on_glitch(tmp_path):
    s = make(tmp_path)
    s.update(reading(), ts(29, 10))
    s.update(reading(total=0), ts(29, 10, 10))
    assert s.reading["energy_total_kwh"] == 42056
    s.update(reading(total=420570), ts(29, 10, 20))
    assert s.reading["energy_total_kwh"] == 42057


def test_survives_restart_and_corruption(tmp_path):
    make(tmp_path).update(reading(), ts(29, 10))
    assert make(tmp_path).mode(ts(29, 10, 5), 0) == LIVE
    (tmp_path / "s.json").write_text("{roto")
    assert make(tmp_path).mode(ts(29, 10, 5), 0) == WAITING


def test_production_problem(tmp_path):
    s = make(tmp_path)
    for i in range(4):
        assert s.values(ts(29, 11, 10 * i), LIVE)["production_problem"] == "OFF"
        s.update(reading(now=0), ts(29, 11, 10 * i))
    assert s.values(ts(29, 11, 31), LIVE)["production_problem"] == "ON"
    s.update(reading(), ts(29, 11, 40))
    assert s.values(ts(29, 11, 41), LIVE)["production_problem"] == "OFF"
    for i in range(6):  # sin sol no es falla
        s.update(reading(now=0, dc="300,0,0,280,0,0,0,0,0"), ts(29, 17, 5 * i))
    assert s.values(ts(29, 17, 31), LIVE)["production_problem"] == "OFF"
