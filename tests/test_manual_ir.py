"""manual_ir: with no IR sensors fitted, operator taps stand in for ENTRY/CAMERA/GAS and a full cycle runs,
logged UNVERIFIED (never POSITION_FEEDBACK_OK); with real sensors the taps are refused."""
from test_dashboard_tools import cmd, ready_line, step


def test_operator_taps_drive_a_full_cycle():
    world, m = ready_line(**{"pins.pi.manual_ir": True})
    assert cmd(world, m, "start")[0]
    step(world, m, until=lambda: m.armed, limit=10)
    assert cmd(world, m, "ir", arg="entry")[0]
    step(world, m, until=lambda: m.state == "MOVE_TO_CAMERA" and m.phase == "seek", limit=30)
    assert cmd(world, m, "ir", arg="cnn")[0]
    step(world, m, until=lambda: m.state == "MOVE_TO_VOC" and m.phase == "seek", limit=60)
    assert cmd(world, m, "ir", arg="voc")[0]
    step(world, m, until=lambda: m.last_cycle is not None and m.state == "IDLE_READY", limit=300)
    c = m.last_cycle
    assert c["ir_source"] == "manual" and c["status"] != "INCOMPLETE", c
    assert not m.faults.active, m.faults.active
    assert m.manual_pos is None                                 # discharge cleared the belt
    evs = list(m.events.ring)
    assert any(e.get("status") == "UNVERIFIED" and "operator reported" in str(e) for e in evs)
    assert not any("POSITION_FEEDBACK_OK" in str(e) for e in evs)


def test_taps_refused_with_real_sensors_and_bad_position():
    world, m = ready_line()
    ok, msg = cmd(world, m, "ir", arg="entry")
    assert not ok and "real IR sensors" in msg
    world, m = ready_line(**{"pins.pi.manual_ir": True})
    assert not cmd(world, m, "ir", arg="exit")[0]



def test_motion_tests_allowed_during_gas_warmup_and_chute_rehomed():
    from test_dashboard_tools import CFG, run_tool
    from fishline.sim.runner import build
    world, m = build(CFG, {"voc.warmup_min": 3})
    world.sensor.boot_t = 0.0                                   # cold sensor node: warm-up still running
    m.running = False
    step(world, m, until=lambda: (m.warmup_left_min or 0) > 0, limit=60)
    assert m.state == "SELF_TEST" and m.tool_permission()[1]
    assert run_tool(world, m, "chute", arg="SPOILED")["status"] == "done"
    assert m.chute_expected == "SPOILED"
    homes = sum(1 for e in m.events.ring if "home chute" in str(e))
    for _ in range(300):                                        # 3 s more warm-up: the chute must stay at SPOILED
        world.step(0.01)
        m.tick()
    assert m.state == "SELF_TEST" and m.chute_expected == "SPOILED"
    assert sum(1 for e in m.events.ring if "home chute" in str(e)) == homes
    step(world, m, until=lambda: m.state == "IDLE_READY", limit=400)
    assert m.chute_expected == "FRESH"                           # re-homed after the test, not just assumed
    assert sum(1 for e in m.events.ring if "home chute" in str(e)) >= 2


def test_wrong_tap_is_refused_not_a_fault():
    world, m = ready_line(**{"pins.pi.manual_ir": True})
    for pos in ("cnn", "voc"):
        ok, msg = cmd(world, m, "ir", arg=pos)
        assert not ok and "ENTRY" in msg, msg
    for _ in range(200):                                        # 2 s of ticks: nothing latches later
        world.step(0.01)
        m.tick()
    assert m.state == "IDLE_READY" and not m.faults.active
    assert m.snapshot()["ir_taps"] == ["entry", "clear"]


def test_warmup_switch_off_skips_the_wait():
    from test_dashboard_tools import CFG
    from fishline.sim.runner import build
    world, m = build(CFG, {"voc.warmup_min": 30})
    world.sensor.boot_t = 0.0                                   # cold sensor node: 30 min warm-up ahead
    step(world, m, until=lambda: (m.warmup_left_min or 0) > 0, limit=60)
    cfg = dict(m.cfg); cfg["voc"] = {**cfg["voc"], "warmup": "off"}
    assert cmd(world, m, "apply_config", cfg=cfg)[0]
    step(world, m, until=lambda: m.state == "IDLE_READY", limit=100)
    assert m.warmup_left_min == 0.0
