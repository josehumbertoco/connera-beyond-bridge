"""main.py completo contra un broker real, un Supervisor simulado y el modulo simulado."""
import http.server
import json
import os
import pathlib
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time

import frames as F
import paho.mqtt.client as mqtt
import pytest
import yaml
from fake_module import FakeModule

ROOT = pathlib.Path(__file__).parents[1] / "connera_beyond_bridge"
BROKER = shutil.which("mosquitto") or "/usr/sbin/mosquitto"
S = "homeassistant/sensor/connera_beyond/"
B = "homeassistant/binary_sensor/connera_beyond/"


def wait(cond, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


@pytest.mark.skipif(not os.path.exists(BROKER), reason="falta mosquitto")
def test_end_to_end(tmp_path):
    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
    (tmp_path / "m.conf").write_text(
        f"user root\nlistener {port} 127.0.0.1\nallow_anonymous false\npassword_file {tmp_path}/pw\n")
    subprocess.run([BROKER.replace("sbin", "bin") + "_passwd", "-b", "-c", f"{tmp_path}/pw", "addons", "x"], check=True)
    os.chmod(tmp_path, 0o755)
    os.chmod(tmp_path / "pw", 0o644)
    # Copia del binario: el perfil AppArmor de Ubuntu impide al instalado leer tmp_path
    exe = shutil.copy(BROKER, tmp_path / "broker")
    broker_log = open(tmp_path / "broker.log", "w+")
    broker = subprocess.Popen([exe, "-c", f"{tmp_path}/m.conf"], stdout=broker_log, stderr=broker_log)

    class Supervisor(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            ok = self.path == "/services/mqtt" and self.headers["Authorization"] == "Bearer tok"
            self.send_response(200 if ok else 401)
            self.end_headers()
            self.wfile.write(json.dumps({"result": "ok", "data": {
                "host": "127.0.0.1", "port": port, "ssl": False, "username": "addons", "password": "x"}}).encode())

        def log_message(self, *a):
            pass

    sup = http.server.HTTPServer(("127.0.0.1", 0), Supervisor)
    threading.Thread(target=sup.serve_forever, daemon=True).start()

    mod = FakeModule(life=60)
    options = yaml.safe_load((ROOT / "config.yaml").read_text())["options"]
    options |= {"inverter_host": "127.0.0.1", "inverter_port": mod.port}
    (tmp_path / "options.json").write_text(json.dumps(options))

    seen = {}
    cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    cli.username_pw_set("addons", "x")
    cli.on_message = lambda c, u, m: seen.__setitem__(m.topic, m.payload.decode())
    cli.on_connect = lambda c, *a: c.subscribe("#", 1)
    assert wait(lambda: socket.socket().connect_ex(("127.0.0.1", port)) == 0), (tmp_path / "broker.log").read_text()
    cli.connect("127.0.0.1", port)
    cli.loop_start()
    # Lo que dejo retenido la 1.x
    cli.publish(B + "alarm_active/state", "ON", 1, True)
    cli.publish(S + "energy_total_kwh/state", "41934.0", 1, True)

    env = os.environ | {"DATA_DIR": str(tmp_path), "SUPERVISOR_TOKEN": "tok", "SHARE_DIR": str(tmp_path / "share"),
                        "SUPERVISOR_URL": f"http://127.0.0.1:{sup.server_port}"}
    app = subprocess.Popen([sys.executable, "main.py"], cwd=ROOT / "app", env=env,
                           stderr=subprocess.PIPE, text=True)
    try:
        assert wait(lambda: seen.get("connera_beyond/bridge/availability") == "online" and mod.clients)
        assert seen["connera_beyond/instant/availability"] == "offline"
        assert wait(lambda: seen.get(B + "alarm_active/state") == "None")

        mod.send(F.LIVE_1 + F.INTERVAL)
        assert wait(lambda: seen.get(S + "ac_power_total/state") == "2370.0")
        assert seen[S + "energy_total_kwh/state"] == "42056.0"
        assert wait(lambda: seen["connera_beyond/instant/availability"] == "online")
        assert seen[B + "inverter_online/state"] == "ON" and seen[B + "data_stale/state"] == "OFF"
        mod.send(F.LIVE_2)
        assert wait(lambda: seen[S + "energy_today_kwh/state"] == "3.858")
        mod.send(F.make("/post_pvi_err.php", "ERR=7"))
        assert wait(lambda: "ERR=7" in seen.get(S + "unknown_frame/state", ""))

        assert seen[S + "interval_status_raw/state"] == "0,0,0,0"
        assert seen[B + "production_problem/state"] == "OFF"
        saved = (tmp_path / "share/connera_beyond/captura.log").read_text()
        assert "ERR=7" in saved and saved.count("post_pvi_2.php") == 1

        docs = {t: json.loads(p) for t, p in seen.items() if t.endswith("/config")}
        assert all(d["unique_id"] == "connera_beyond_" + t.split("/")[-2] for t, d in docs.items())
        assert all(d["state_topic"] == t.replace("/config", "/state") for t, d in docs.items())
        dead = {d["unique_id"] for d in docs.values()
                if {"topic": "connera_beyond/unsupported/availability"} in d["availability"]}
        assert all(d["device"]["model"] == "BEYOND5KM2/2" for d in docs.values())
        assert "connera_beyond_income_total" in dead
        assert "connera_beyond_wifi_strength" in dead and "connera_beyond_mppt3_power" in dead
        assert "connera_beyond_mppt2_power" not in dead
        assert mod.received == b""

        app.send_signal(signal.SIGTERM)
        assert app.wait(10) == 0
        assert wait(lambda: seen["connera_beyond/bridge/availability"] == "offline")
        assert "Traceback" not in app.stderr.read()
    finally:
        app.kill()
        cli.loop_stop()
        broker.terminate()
        mod.close()
        sup.shutdown()
