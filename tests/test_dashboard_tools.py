"""Dashboard Tests/Settings/System buttons against the simulated line: each test runs, refusals are clear,
a fault mid-jog stops the belt, and 10x button spam over real HTTP never wedges the machine."""
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from fishline.sim.runner import build

ROOT = Path(__file__).resolve().parent.parent
CFG = ROOT / "config" / "machine_config.example.toml"


def ready_line(**over):
    world, m = build(CFG, over or None)
    m.running = False                       # no fillets: the tests own the line
    step(world, m, until=lambda: m.state == "IDLE_READY", limit=120)
    return world, m


def step(world, m, until, limit=60.0, dt=0.01):
    t_end = world.clock.t + limit
    while world.clock.t < t_end:
        world.step(dt)
        m.tick()
        if until():
            return
    raise AssertionError(f"timed out in {m.state}/{m.phase}; tool={m.tool}")


def cmd(world, m, *a, **kw):
    """Machine.command() blocks until tick() handles it; tick from here instead."""
    box = {"done": threading.Event()}
    m.cmdq.put((a[0], kw, box))
    while not box["done"].is_set():
        world.step(0.01)
        m.tick()
    return box["ok"], box["msg"]


def run_tool(world, m, tool, arg=None, limit=60):
    ok, msg = cmd(world, m, "tool", tool=tool, arg=arg)
    assert ok, msg
    step(world, m, until=lambda: m.tool_gen is None, limit=limit)
    return m.tool


def test_check_everything_covers_every_part():
    world, m = ready_line()
    t = run_tool(world, m, "all")
    parts = {line["part"]: line["status"] for line in t["lines"]}
    for p in ("Temperature / humidity", "MQ137", "TGS2603", "Camera", "CNN model",
              "Inspection light ON", "Inspection light OFF", "VOC fan ON", "VOC fan OFF"):
        assert parts.get(p) == "OK", (p, t["lines"])
    assert t["status"] == "done"
    assert m.motor.status.get("belt") == "STOP" and m.sensor.status.get("fan") == "0"
    assert m.state == "IDLE_READY"


def test_one_test_at_a_time_and_bad_arguments_refused():
    world, m = ready_line()
    assert cmd(world, m, "tool", tool="gas")[0]
    ok, msg = cmd(world, m, "tool", tool="env")
    assert not ok and "running" in msg
    step(world, m, until=lambda: m.tool_gen is None)
    for tool, arg in (("light", "BLINK"), ("chute", "LEFT"), ("belt", 99), ("belt", "x"), ("nope", None)):
        ok, msg = cmd(world, m, "tool", tool=tool, arg=arg)
        assert not ok and msg, (tool, arg)


def test_chute_and_belt_jog_use_operator_speed():
    world, m = ready_line()
    sent = []
    orig = m.motor.send
    m.motor.send = lambda typ, *a: (sent.append((typ, *a)), orig(typ, *a))[1]
    assert run_tool(world, m, "chute", "FRESH")["status"] == "done" and m.chute_expected == "FRESH"
    t = run_tool(world, m, "belt", 1)
    assert t["status"] == "done", t
    assert ("BELT", "FWD", 400) in sent and sent[-1][:2] == ("BELT", "STOP")
    step(world, m, until=lambda: m.motor.status.get("belt") == "STOP", limit=2)


def test_estop_blocks_motion_and_aborts_a_running_jog():
    world, m = ready_line()
    run_tool(world, m, "chute", "REVIEW")
    assert cmd(world, m, "tool", tool="belt", arg=5)[0]
    step(world, m, until=lambda: m.motor.status.get("belt") == "FWD")
    world.estop = True
    step(world, m, until=lambda: m.tool_gen is None)
    assert m.tool["status"] == "failed" and m.state == "EMERGENCY_STOP"
    step(world, m, until=lambda: m.motor.status.get("belt") == "STOP", limit=5)
    ok, msg = cmd(world, m, "tool", tool="chute", arg="FRESH")
    assert not ok and "E-STOP" in msg
    assert run_tool(world, m, "light", "ON")["status"] == "done"      # non-moving tests still work for diagnosis
    assert run_tool(world, m, "light", "OFF")["status"] == "done"


def test_fan_on_switches_itself_off():
    world, m = ready_line()
    run_tool(world, m, "fan", "ON")
    assert m.sensor.status.get("fan") == "1"
    step(world, m, until=lambda: m.sensor.status.get("fan") == "0", limit=70)


def test_failed_parts_are_named():
    world, m = ready_line()
    world.faults["mq137_open"] = True
    world.faults["camera_missing"] = True
    t = run_tool(world, m, "all")
    parts = {line["part"]: line for line in t["lines"]}
    assert parts["MQ137"]["status"] == "FAIL" and "wire" in parts["MQ137"]["detail"]
    assert parts["TGS2603"]["status"] == "OK"
    assert parts["Camera"]["status"] == "FAIL" and "CAM-001" in parts["Camera"]["detail"]
    assert t["status"] == "failed"


def test_tool_blocks_a_new_cycle_until_done():
    world, m = ready_line()
    m.running = True
    assert cmd(world, m, "tool", tool="gas")[0]
    world.add_fillet({"cnn": ("fresh", 0.95)})
    step(world, m, until=lambda: m.tool_gen is None)
    assert m.cycle is None or m.tool["t1"] <= m.cycle["t0"]
    step(world, m, until=lambda: m.cycle is not None, limit=10)


def test_settings_speed_validated_and_applied():
    from fishline.dashboard.server import Dashboard
    world, m = ready_line()
    d = Dashboard(m, CFG, ROOT / "logs" / "_test_overrides.json", "127.0.0.1", 0).serve_background()
    try:
        d.m.command = lambda name, **kw: cmd(world, m, name, **kw)
        assert not d.save_config({"conveyor.speed_hz": 5000})["ok"]
        assert not d.save_config({"conveyor.speed_hz": 300.5})["ok"]
        assert d.save_config({"conveyor.speed_hz": 800, "voc.sample_count": 12})["ok"]
        step(world, m, until=lambda: m.cfg["conveyor"]["speed_hz"] == 800)
        assert m.snapshot()["speed_hz"] == 800
        view = d.config_view()
        assert {o["group"] for o in view["operator"]} >= {"Conveyor belt", "Gas sensors (VOC)", "Decision rules"}
        assert d.system("reboot") == {"ok": False, "msg": "not available in simulation"}
        assert not d.system("format_disk")["ok"]
    finally:
        d.shutdown()
        (ROOT / "logs" / "_test_overrides.json").unlink(missing_ok=True)


@pytest.fixture
def live_dash():
    """Real HTTP server + a thread ticking the simulated machine, like the Pi's main loop."""
    from fishline.dashboard.server import Dashboard
    world, m = ready_line()
    orig = m._start_tool
    overlaps = m.overlaps = []

    def guarded(name, arg):             # never two tests at once, however fast the clicks come
        busy = m.tool_gen is not None
        ok, msg = orig(name, arg)
        if ok and busy:
            overlaps.append(name)
        return ok, msg
    m._start_tool = guarded
    d = Dashboard(m, CFG, ROOT / "logs" / "_test_overrides2.json", "127.0.0.1", 0).serve_background()
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            world.step(0.02)
            m.tick()
            time.sleep(0.002)
    threading.Thread(target=loop, daemon=True).start()
    yield f"http://127.0.0.1:{d.port}", world, m
    stop.set()
    d.shutdown()
    (ROOT / "logs" / "_test_overrides2.json").unlink(missing_ok=True)


def post(url, body):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=5).read())
    except urllib.error.HTTPError as e:     # 400 for junk input is the right answer: read its message
        return json.loads(e.read())


def test_spam_every_button_10x_over_http(live_dash):
    base, world, m = live_dash
    buttons = [("/api/tool", {"tool": "all"}), ("/api/tool", {"tool": "gas"}), ("/api/tool", {"tool": "env"}),
               ("/api/tool", {"tool": "camera"}), ("/api/tool", {"tool": "light", "arg": "ON"}),
               ("/api/tool", {"tool": "light", "arg": "OFF"}), ("/api/tool", {"tool": "fan", "arg": "ON"}),
               ("/api/tool", {"tool": "fan", "arg": "OFF"}), ("/api/tool", {"tool": "chute", "arg": "SPOILED"}),
               ("/api/tool", {"tool": "chute", "arg": "REVIEW"}), ("/api/tool", {"tool": "belt", "arg": 1}),
               ("/api/cmd", {"cmd": "start"}), ("/api/cmd", {"cmd": "stop"}), ("/api/cmd", {"cmd": "ack"}),
               ("/api/cmd", {"cmd": "reset"}), ("/api/system", {"action": "restart_app"}),
               ("/api/tool", {"tool": 123}), ("/api/cmd", {"cmd": "rm -rf"})]
    for path, body in buttons:
        rs = []
        threads = [threading.Thread(target=lambda: rs.append(post(base + path, body))) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(rs) == 10 and all("ok" in r and r.get("msg") for r in rs), (path, body, rs)
        if path == "/api/tool" and isinstance(body["tool"], str):
            assert any(r["ok"] for r in rs), (body, rs)          # the button works...
            assert sum(not r["ok"] and "running" in r["msg"] for r in rs) >= 1 or body["tool"] == "env", rs
        deadline = time.time() + 30
        while m.tool_gen is not None and time.time() < deadline:
            time.sleep(0.05)
        assert m.tool_gen is None, f"{body} never finished: {m.tool}"
        m.running = False
    assert m.overlaps == [], f"two tests ran at once: {m.overlaps}"
    state = json.loads(urllib.request.urlopen(base + "/api/state", timeout=5).read())
    assert state["state"] == "IDLE_READY" and not state["faults_active"], state["faults_active"]
    assert state["nodes"]["motor"]["status"]["belt"] == "STOP"
    assert json.loads(urllib.request.urlopen(base + "/api/config", timeout=5).read())["operator"]


def test_estop_at_power_on_still_connects_boards_for_tests():
    """Found on the real Pi: E-STOP latched before the handshake left both boards 'offline' on the Test page."""
    world, m = build(CFG)
    world.estop = True
    step(world, m, until=lambda: m.state == "EMERGENCY_STOP", limit=30)
    step(world, m, until=lambda: m.motor.alive() and m.sensor.alive(), limit=15)
    assert run_tool(world, m, "light", "ON")["status"] == "done"
    assert run_tool(world, m, "light", "OFF")["status"] == "done"
    assert run_tool(world, m, "gas")["status"] in ("done", "check")
    assert not cmd(world, m, "tool", tool="belt", arg=1)[0]
    assert m.motor.status.get("belt") == "STOP"
