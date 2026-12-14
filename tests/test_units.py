"""Unit tests: config validation, protocol, node link, VOC evaluation, fusion, faults, records, dashboard API."""
import itertools
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from fishline import config as C, fusion, protocol, voc
from fishline.events import RecordStore
from fishline.faults import CATALOGUE
from fishline.hw.link import NodeLink

ROOT = Path(__file__).resolve().parent.parent
CFG = ROOT / "config" / "machine_config.example.toml"


def load(**extra):
    return C.load(CFG, extra={"_skip_model_check": True, **extra})


# ------------------------------------------------------------------ config
def test_example_config_valid_including_model_file():
    cfg, problems = C.load(CFG)
    assert problems == []


@pytest.mark.parametrize("extra,key,words", [
    ({"pins.motor_node.light_relay": 8}, "pins.motor_node.light_relay", "duplicate"),
    ({"conveyor.start_hz": 3000}, "conveyor.start_hz", "must not exceed"),
    ({"pins.pi.voc_ir": 2}, "pins.pi.voc_ir", "not usable"),
    ({"relays.fan.active_low": "low"}, "relays.fan.active_low", "polarity"),
    ({"camera.min_mean": 240}, "camera.min_mean", "less than"),
    ({"chute.angle_review": 90}, "chute.angle_*", "different"),
    ({"conveyor.step_hz": 0}, "conveyor.step_hz", "between"),
    ({"conveyor.checkpoint_timeout_s": 40}, "conveyor.max_belt_run_s", "exceed"),
    ({"fusion.voc_mode": "required"}, "fusion.voc_mode", "r0_kohm"),
    ({"voc.min_valid_sensors": 3}, "voc.min_valid_sensors", "only 2"),
    ({"model.labels": ["good", "bad"]}, "model.labels", "fresh"),
    ({"voc.sensors.tgs2603.adc": "A0"}, "voc.sensors.tgs2603.adc", "same input"),
    ({"link.node_timeout_ms": 500}, "link.node_timeout_ms", "3 x"),
    ({"camera.backend": "ip"}, "camera.backend", "one of"),
    ({"environment.bme680_address": 0x40}, "environment.bme680_address", "0x76"),
])
def test_config_rules(extra, key, words):
    _, problems = load(**extra)
    assert any(k == key and words in r for k, r in problems), problems


def test_missing_model_file_named():
    _, problems = C.load(CFG, extra={"model.path": "models/nope.keras"})
    assert any(k == "model.path" and "not found" in r for k, r in problems)


def test_operator_values():
    assert C.check_operator_value("voc.sample_count", 12) == (12, None)
    assert C.check_operator_value("voc.sample_count", 2.5)[1]
    assert C.check_operator_value("model.confidence_threshold", 0.3)[1]
    assert C.check_operator_value("pins.pi.entry_ir", 5)[1] == "not operator-editable"
    assert C.check_operator_value("fusion.voc_mode", "maybe")[1]


def test_firmware_hash_changes_with_pins_only():
    cfg, _ = load()
    h = C.firmware_hash(cfg, "motor")
    assert C.firmware_hash(C.with_overrides(cfg, {"voc.pre_purge_s": 9}), "motor") == h
    assert C.firmware_hash(C.with_overrides(cfg, {"pins.motor_node.step": 12}), "motor") != h


# ------------------------------------------------------------------ protocol + link
def test_protocol_roundtrip_and_corruption():
    f = protocol.encode(17, "BELT", "FWD")
    assert protocol.decode(f) == {"seq": 17, "type": "BELT", "args": ["FWD"]}
    bad = f.replace(b"FWD", b"FWE")
    assert protocol.decode(bad) is None
    assert protocol.decode(b"garbage") is None
    assert protocol.kv(["a=1", "b=x"]) == {"a": "1", "b": "x"}


class FakeClock:
    t = 0.0

    def now(self):
        return self.t


class FakePort:
    def __init__(self):
        self.written, self.incoming = [], []

    def write(self, b):
        self.written.append(protocol.decode(b))

    def read_lines(self):
        out, self.incoming = self.incoming, []
        return out


def test_link_retries_same_seq_then_times_out():
    clk, port = FakeClock(), FakePort()
    cfg, _ = load()
    link = NodeLink("motor", port, clk, cfg["link"])
    seq = link.send("BELT", "FWD")
    for _ in range(10):
        clk.t += 0.31
        link.poll()
    sent = [w for w in port.written if w["type"] == "BELT"]
    assert [w["seq"] for w in sent] == [seq] * (1 + cfg["link"]["retries"])
    assert link.result(seq) == "timeout"


def test_link_ack_nak_stray_and_reboot():
    clk, port = FakeClock(), FakePort()
    cfg, _ = load()
    link = NodeLink("motor", port, clk, cfg["link"])
    a, b = link.send("BELT", "FWD"), link.send("CHUTE", "FRESH")
    port.incoming = [protocol.encode(a, "ACK", "BELT"), protocol.encode(b, "NAK", "CHUTE", "belt_running"),
                     protocol.encode(a, "ACK", "BELT"), protocol.encode(0, "HELLO", "boot=1"),
                     protocol.encode(0, "HELLO", "boot=2")]
    link.poll()
    assert link.result(a) == "ack" and link.result(b) == "nak:belt_running"
    assert any("stray" in n for n in link.protocol_notes)
    assert link.boot_changes == [("1", "2")]


# ------------------------------------------------------------------ VOC
def _samples(mq, tgs, n=10, jitter=5):
    return [[mq + (i % 3) * jitter, tgs + (i % 2) * jitter] for i in range(n)]


def test_voc_validity_reasons():
    cfg, _ = load()
    r, f = voc.evaluate(cfg, _samples(0, 1200))
    assert not r["sensors"]["mq137"]["valid"] and "open" in r["sensors"]["mq137"]["reason"]
    assert not r["valid"] and ("VOC-004", {"valid": 1, "need": 2}) in f
    r, _ = voc.evaluate(cfg, _samples(800, 4990))
    assert "short" in r["sensors"]["tgs2603"]["reason"]
    r, f = voc.evaluate(cfg, _samples(800, 1234, jitter=0))
    assert r["sensors"]["tgs2603"]["reason"] == "stuck" and f[0][0] == "VOC-002"
    r, _ = voc.evaluate(cfg, [[-1, 1200]] * 10)
    assert "ADC read error" in r["sensors"]["mq137"]["reason"]
    r, _ = voc.evaluate(cfg, _samples(800, 1200))
    assert r["valid"] and r["verdict"] is None, "no thresholds configured -> no verdict, never invented"


def test_voc_ratio_verdicts():
    from fishline.sim.runner import SIM_VOC_CAL
    cfg, _ = load(**SIM_VOC_CAL)
    assert voc.evaluate(cfg, _samples(800, 1200))[0]["verdict"] == "fresh"
    assert voc.evaluate(cfg, _samples(2000, 1200))[0]["verdict"] == "spoiled"   # one spoiled sensor is enough
    assert voc.evaluate(cfg, _samples(1300, 1200))[0]["verdict"] is None          # mq137 Rs/R0 0.71: between limits


# ------------------------------------------------------------------ fusion
def test_fusion_never_fresh_without_complete_evidence():
    """Exhaustive: FRESH only if every required piece of evidence is present and agrees."""
    for mode, dis, allow in itertools.product(("required", "advisory", "disabled"), ("review", "spoiled"), (False, True)):
        fc = {"voc_mode": mode, "disagreement": dis, "anomaly_flag": "review", "allow_unvalidated_camera": allow}
        for valid, conf, label, dom, an, vvalid, vv in itertools.product(
                (True, False), (True, False), ("fresh", "spoiled", "x"), (True, False),
                ("clean", "flag_for_inspection", "invalid_input:bad_area", "not_run"), (True, False),
                ("fresh", "spoiled", None)):
            cnn = {"valid": valid, "confident": conf, "label": label, "domain_ok": dom, "confidence": 0.9}
            out, reasons = fusion.decide(fc, cnn, {"verdict": an}, {"valid": vvalid, "verdict": vv})
            if out == fusion.FRESH:
                assert valid and conf and label == "fresh" and (dom or allow) and an == "clean", (fc, cnn, an)
                if mode != "disabled":
                    assert vvalid and vv != "spoiled"
                if mode == "required":
                    assert vv == "fresh"
            assert reasons


def test_fusion_policy_cases():
    fc = {"voc_mode": "required", "disagreement": "review", "anomaly_flag": "review", "allow_unvalidated_camera": False}
    good = {"valid": True, "confident": True, "label": "fresh", "domain_ok": True, "confidence": 0.95}
    sp = dict(good, label="spoiled")
    clean = {"verdict": "clean"}
    assert fusion.decide(fc, good, clean, {"valid": True, "verdict": "fresh"})[0] == "FRESH"
    assert fusion.decide(fc, sp, clean, {"valid": True, "verdict": "spoiled"})[0] == "SPOILED"
    assert fusion.decide(fc, good, clean, {"valid": True, "verdict": "spoiled"})[0] == "REVIEW"
    assert fusion.decide({**fc, "disagreement": "spoiled"}, good, clean, {"valid": True, "verdict": "spoiled"})[0] == "SPOILED"
    assert fusion.decide({**fc, "voc_mode": "advisory"}, sp, clean, {"valid": True, "verdict": None})[0] == "SPOILED"
    assert fusion.decide({**fc, "voc_mode": "advisory"}, good, clean, {"valid": False, "verdict": None})[0] == "REVIEW"


# ------------------------------------------------------------------ faults / records
def test_every_fault_code_used_is_catalogued():
    used = set()
    for p in (ROOT / "fishline").rglob("*.py"):
        used |= set(re.findall(r'"([A-Z]{3,5}-\d{3})"', p.read_text(encoding="utf-8")))
    assert used - set(CATALOGUE) == set()
    doc = ROOT / "docs" / "FAULT_DIAGNOSTICS.md"
    if doc.exists():                    # the code-only release has no docs folder
        assert [c for c in CATALOGUE if c not in doc.read_text(encoding="utf-8")] == [], "fault doc out of date"


def test_interrupted_cycle_survives_restart(tmp_path):
    db = tmp_path / "r.sqlite3"
    s = RecordStore(str(db))
    s.save({"id": "FL-1", "started": 1.0, "status": "INCOMPLETE"})
    s.db.close()
    assert RecordStore(str(db)).get("FL-1")["status"] == "INTERRUPTED"


def test_csv_export_has_header():
    s = RecordStore()
    s.save({"id": "FL-1", "started": 1.0, "status": "COMPLETE", "outcome": "FRESH", "cnn": {"label": "fresh"}})
    text = s.csv()
    assert text.splitlines()[0].startswith("id,started") and "FL-1" in text


# ------------------------------------------------------------------ dashboard API (simulated line)
@pytest.fixture
def dash(tmp_path):
    from fishline.dashboard.server import Dashboard
    from fishline.sim.runner import build
    world, m = build(CFG)
    d = Dashboard(m, CFG, tmp_path / "ov.json", "127.0.0.1", 0, 200).serve_background()
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            world.step(0.01)
            m.tick()
            time.sleep(0.001)
    threading.Thread(target=loop, daemon=True).start()
    for _ in range(300):                       # wait for self-test
        if m.state == "IDLE_READY":
            break
        time.sleep(0.01)
    yield d, m, tmp_path
    stop.set()
    d.shutdown()


def _req(d, path, body=None):
    url = f"http://127.0.0.1:{d.port}{path}"
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, {"Content-Type": "application/json"}), timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_dashboard_api(dash):
    d, m, tmp = dash
    code, body = _req(d, "/api/state")
    st = json.loads(body)
    assert code == 200 and st["state"] == "IDLE_READY" and st["mode"] == "simulation"
    code, body = _req(d, "/")
    assert code == 200 and b"Fish QC Line" in body
    code, body = _req(d, "/api/cmd", {"cmd": "reset"})
    assert json.loads(body)["ok"] is False                      # nothing to reset: refused by the machine
    code, _ = _req(d, "/api/cmd", {"cmd": "belt_fwd"})
    assert code == 400                                          # no direct actuator commands exist
    code, body = _req(d, "/api/config", {"voc.sample_count": 1})
    assert json.loads(body)["ok"] is False
    code, body = _req(d, "/api/config", {"pins.pi.entry_ir": 5})
    assert json.loads(body)["ok"] is False
    code, body = _req(d, "/api/config", {"voc.sample_count": 12})
    assert json.loads(body)["ok"] is True and json.loads((tmp / "ov.json").read_text()) == {"voc.sample_count": 12}
    code, body = _req(d, "/api/records.csv")
    assert code == 200 and body.startswith(b"id,")
    code, _ = _req(d, "/images/../../config/machine_config.example.toml")
    assert code == 404


def test_node_executes_retransmitted_stop_even_out_of_order():
    """Review finding: a retransmitted safe command arriving after a newer one must still act."""
    from fishline.sim.world import World
    cfg, _ = load()
    w = World(cfg)
    n = w.motor
    n.receive(protocol.encode(5, "LIGHT", "ON"))
    n.belt = "FWD"
    n.outbox.clear()
    n.receive(protocol.encode(4, "BELT", "STOP"))        # older seq, but a safe command
    assert n.belt == "STOP" and protocol.decode(n.outbox[-1])["type"] == "ACK"
    n.receive(protocol.encode(3, "BELT", "FWD"))         # older seq, unsafe -> refused
    assert n.belt == "STOP" and protocol.decode(n.outbox[-1])["args"][-1] == "out_of_order"


def test_reboot_detected_from_status_frame_when_boot_event_lost():
    clk, port = FakeClock(), FakePort()
    cfg, _ = load()
    link = NodeLink("motor", port, clk, cfg["link"])
    port.incoming = [protocol.encode(0, "HELLO", "boot=7"), protocol.encode(0, "ST", "belt=STOP", "boot=8")]
    link.poll()
    assert link.boot_changes == [("7", "8")]


def test_incomplete_voc_sampling_is_invalid():
    from fishline.sim.runner import SIM_VOC_CAL
    cfg, _ = load(**SIM_VOC_CAL)
    r, _ = voc.evaluate(cfg, _samples(800, 1200, n=3))
    assert r["valid"] is False and r["complete"] is False and r["verdict"] is None


def test_no_fish_is_review_never_a_grade():
    cnn = {"valid": True, "label": "no_fish", "confidence": .99, "confident": True, "domain_ok": True}
    for voc in ({"valid": True, "verdict": "spoiled"}, {"valid": False}):
        outcome, why = fusion.decide({"voc_mode": "required", "disagreement": "spoiled", "anomaly_flag": "review",
                                      "allow_unvalidated_camera": False}, cnn, {"verdict": "clean"}, voc)
        assert outcome == "REVIEW" and "no fillet" in why[0]


def test_cloud_publisher_is_outgoing_only_and_never_stops_the_line(monkeypatch, capsys):
    from fishline.cloud import CloudPublisher
    c = dict(enabled=True, host="h", port=8883, topic="fishline/state", publish_ms=1000)

    class Client:
        sent = []
        fail = False

        def username_pw_set(self, u, p): self.auth = (u, p)
        def tls_set(self): self.tls = True
        def connect_async(self, h, p): self.to = (h, p)
        def loop_start(self): pass
        def loop_stop(self): pass
        def disconnect(self): pass
        def subscribe(self, *a): raise AssertionError("the machine must not subscribe to anything")

        def publish(self, topic, body, qos, retain):
            if Client.fail:
                raise OSError("no internet")
            Client.sent.append((topic, body, retain))

    monkeypatch.delenv("FISHLINE_HIVEMQ_PASSWORD", raising=False)
    monkeypatch.setenv("FISHLINE_HIVEMQ_USERNAME", "u")
    assert CloudPublisher(c, dict, Client).start() is False      # no password: no connection, no crash
    monkeypatch.setenv("FISHLINE_HIVEMQ_PASSWORD", "p")
    pub = CloudPublisher({**c, "publish_ms": 100000}, lambda: {"state": "IDLE_READY"}, Client)
    assert pub.start() and pub.client.tls and pub.client.to == ("h", 8883)
    pub.publish_once()
    assert Client.sent == [("fishline/state", '{"state": "IDLE_READY"}', True)]
    Client.fail = True
    pub.publish_once()                                           # a lost connection must not raise
    pub.stop()


def test_bench_talk_returns_the_node_reply():
    from fishline import bench
    from fishline.hw.link import NodeLink
    from fishline.hw.real import WallClock
    from fishline import protocol
    lc = dict(ack_timeout_ms=300, retries=2, heartbeat_ms=250, pi_timeout_ms=1500)

    class Port:
        out = []

        def write(self, b):
            seq = int(b[1:].split(b",")[0])
            self.out.append(protocol.encode(seq, "NAK", seq, "chute_not_ready"))

        def read_lines(self):
            o, Port.out = Port.out, []
            return o
    assert bench.talk(NodeLink("motor", Port(), WallClock(), lc), WallClock(), "BELT", "FWD") == "nak:chute_not_ready"


# ------------------------------------------------------------------ BME680 driver
def test_bme680_reads_without_gas_and_reconnects(monkeypatch):
    from types import SimpleNamespace as NS
    from fishline.hw.real import Bme680
    calls = {"opened": 0, "gas": []}
    script = [OSError("bus error"), False, True]         # dropped bus -> no data yet -> good reading

    class Fake:
        data = NS(temperature=24.567, humidity=61.234)

        def __init__(self, addr, i2c):
            calls["opened"] += 1
            assert addr == 0x77

        def set_gas_status(self, value):
            calls["gas"].append(value)

        def get_sensor_data(self):
            step = script.pop(0)
            if isinstance(step, Exception):
                raise step
            return step

    monkeypatch.setitem(sys.modules, "bme680", NS(BME680=Fake, DISABLE_GAS_MEAS=0))
    monkeypatch.setitem(sys.modules, "smbus2", NS(SMBus=lambda bus: NS(close=lambda: None)))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    assert Bme680(1, 0x77).read() == (24.57, 61.23, None)
    assert calls == {"opened": 2, "gas": [0, 0]}         # reopened after the bus error, heater stays off

    script[:] = [OSError("gone")] * 3
    assert Bme680(1, 0x77).read() == (None, None, "gone")   # failure is reported, never a stale value


def test_belt_refused_until_chute_move_finished_on_the_pi():
    """The Pi holds the belt until a chute move has had its travel time."""
    from fishline.sim.runner import build
    world, m = build(CFG)
    assert m.chute_expected is None
    assert not m._start_tool("belt", 1)[0]                          # never moved since boot
    for _ in range(3000):
        world.step(0.01)
        m.tick()
        if m.state == "IDLE_READY":
            break
    assert m.chute_expected == "FRESH" and m.chute_status == "FRESH"
    assert m._chute_cmd("SPOILED") and m.chute_status == "MOVING"
    assert not m._start_tool("belt", 1)[0]                          # still inside the travel time
    for _ in range(200):
        world.step(0.01)
        m.tick()
    assert m.chute_status == "SPOILED"
    assert world.motor.handle("CHUTE", ["FRESH", "30"]) == "unknown"   # the simulated chute is SimChute, not the motor node


def test_chute_gpio_failure_is_a_named_fault():
    from fishline.sim.runner import build
    world, m = build(CFG)
    world.faults["chute_gpio_fail"] = True
    for _ in range(3000):
        world.step(0.01)
        m.tick()
        if m.state == "FAULT":
            break
    assert m.state == "FAULT" and "ACT-002" in [f["code"] for f in m.faults.active]


def test_chute_refused_by_motor_node_is_a_fault_not_a_silent_move():
    from fishline.hw.real import MotorChute
    from fishline.sim.runner import build

    class Link:
        def alive(self): return True
        def send(self, *a): return 7
        def result(self, seq): return "nak:belt_running" if seq == 7 else None

    world, m = build(CFG)
    m.chute = MotorChute(Link(), 9)
    assert m._chute_cmd("SPOILED") and m.chute_status == "MOVING"
    m._chute_poll(m.now())
    assert m.chute_status == "NONE" and "ACT-002" in [f["code"] for f in m.faults.active]


def test_bench_demo_truth_table():
    from fishline import config as C
    from fishline.bench import demo_decide
    cfg, _ = C.load(Path(__file__).resolve().parent.parent / "config" / "machine_config.example.toml")
    cfg["fusion"]["voc_mode"] = "required"
    want = {("fresh", "fresh"): "FRESH", ("spoiled", "spoiled"): "SPOILED", ("fresh", "spoiled"): "REVIEW",
            ("spoiled", "fresh"): "REVIEW", ("unsure", "fresh"): "REVIEW", ("failed", "fresh"): "REVIEW",
            ("fresh", "failed"): "REVIEW", ("fresh", "no verdict"): "REVIEW"}
    for (cnn, voc), out in want.items():
        assert demo_decide(cfg, cnn, voc)[0] == out, (cnn, voc)


def test_chute_angle_is_an_operator_setting_sent_with_the_command():
    from fishline.sim.runner import build
    from test_dashboard_tools import run_tool
    world, m = build(CFG, {"chute.angle_fresh": 45})
    for _ in range(3000):
        world.step(0.01)
        m.tick()
        if m.state == "IDLE_READY":
            break
    assert run_tool(world, m, "chute", arg="FRESH")["status"] == "done"
    assert round(world.chute_angle) == 45
    assert C.check_operator_value("chute.angle_fresh", 181)[1]          # out of range refused
    assert "ANGLE_FRESH" not in C.firmware_values(m.cfg)["motor"]      # changing it needs no reflash


def test_motor_chute_sends_angle_and_refuses_when_node_offline():
    from fishline.hw.real import MotorChute

    class Link:
        up, sent = True, []
        def alive(self): return self.up
        def send(self, *a): self.sent.append(a)

    link = Link()
    ch = MotorChute(link, 9)
    assert ch.move(150, pos="SPOILED") == 544 + 1856 * 150 // 180
    assert link.sent == [("CHUTE", "SPOILED", 150)] and ch.where == "motor node D9"
    link.up = False
    with pytest.raises(RuntimeError):
        ch.move(90, pos="REVIEW")


def test_manual_ir_is_an_operator_switch_that_only_takes_real_booleans():
    assert C.check_operator_value("pins.pi.manual_ir", False) == (False, None)
    assert C.check_operator_value("pins.pi.manual_ir", True) == (True, None)
    assert C.check_operator_value("pins.pi.manual_ir", "false")[0] is None   # a string must not turn into True


def test_entry_flicker_during_safety_hold_does_not_cancel_but_real_removal_does():
    from fishline.sim.runner import build
    world, m = build(Path(__file__).resolve().parent.parent / "config" / "machine_config.example.toml")

    def run(seconds):
        for _ in range(int(seconds / 0.01)):
            world.step(0.01); m.tick()

    def detect():
        run(60)
        while not (m.state == "IDLE_READY" and m.armed):
            run(0.1)
        m._do_command("start", {})
        f = world.add_fillet({"cnn": ("fresh", 0.95)})
        while m.state != "FILLET_DETECTED":
            run(0.01)
        return f

    f = detect(); cid = m.cycle["id"]
    f.bin = "lifted"; run(0.4); f.bin = None     # 0.4 s flicker: shorter than ENTRY_DROPOUT_S (1 s)
    run(0.2)
    assert m.state == "FILLET_DETECTED" and m.cycle["id"] == cid    # same cycle, not cancelled and restarted
    f.bin = "lifted"; run(1.5)                    # really taken away
    assert m.state == "IDLE_READY" and m.cycle is None


def test_bruise_scan_area_ignores_everything_outside_the_belt():
    import numpy as np
    from fishline.vision.anomaly_detector import AnomalyConfig, build_fillet_mask
    img = np.full((480, 640, 3), (140, 90, 40), np.uint8)           # blue belt
    img[20:100, 100:500] = (120, 170, 210)                          # orange-ish "lid" above the belt edge
    assert build_fillet_mask(img, AnomalyConfig()).any()            # whole photo: the lid is taken for a fillet
    assert not build_fillet_mask(img, AnomalyConfig(roi=(0.0, 0.26, 0.78, 0.89))).any()
    cfg, problems = load()
    assert not [k for k, _ in problems if k == "anomaly.roi"]
    assert C.get(cfg, "anomaly.roi") == [0.0, 0.0, 1.0, 1.0]        # default: whole photo, behaviour unchanged
    assert C.get(cfg, "anomaly.bg_ab") == []


def test_bruise_scan_finds_pale_flesh_on_a_red_sheet():
    import numpy as np
    from fishline.vision.anomaly_detector import AnomalyConfig, build_fillet_mask
    img = np.full((480, 640, 3), (90, 110, 230), np.uint8)          # red/orange sheet (BGR)
    img[180:320, 200:420] = (215, 215, 215)                         # pale, colourless flesh
    m = build_fillet_mask(img, AnomalyConfig(bg_ab=(152.0, 148.0), roi=(0.05, 0.27, 0.81, 0.79)))
    assert 0.8 < m[180:320, 200:420].mean() / 255 and m[:150].sum() == 0


def test_bruise_scan_tilted_belt_area_and_belt_colour_measured_per_photo():
    import numpy as np
    from fishline.vision.anomaly_detector import AnomalyConfig, build_fillet_mask, roi_mask
    img = np.full((480, 640, 3), (200, 205, 210), np.uint8)         # pale wood rails, same colour as flesh
    belt = roi_mask(img.shape, (0.0, 0.31, 0.80, 0.25, 0.80, 0.71, 0.0, 0.81)) > 0
    assert belt[240, 300] and not belt[130, 300] and not belt[370, 500]   # slanted edges followed
    img[belt] = (150, 110, 90)                                      # blue belt (BGR); colour never configured
    img[200:300, 150:350] = (205, 208, 212)                         # pale fillet
    img[215:240, 180:330] = (110, 100, 95)                          # dark bluish skin strip along its top
    m = build_fillet_mask(img, AnomalyConfig(roi=(0.0, 0.31, 0.80, 0.25, 0.80, 0.71, 0.0, 0.81)))
    assert m[250:300, 160:340].mean() > 250                         # flesh found
    assert m[130].sum() == 0 and m[400:].sum() == 0                 # rails above/below the belt are not fillet
    cfg, problems = load(**{"anomaly.roi": [0.0, 0.31, 0.80, 0.25, 0.80, 0.71, 0.0, 0.81]})
    assert not [k for k, _ in problems if k == "anomaly.roi"]
    _, problems = load(**{"anomaly.roi": [0.0, 0.31, 0.80]})
    assert [k for k, _ in problems if k == "anomaly.roi"]


def test_event_time_is_the_wall_clock_not_uptime():
    from fishline.events import EventLog
    from fishline.hw.real import WallClock
    assert EventLog(WallClock()).emit("INFO", "x", "y")["time"][:4] >= "2026"
