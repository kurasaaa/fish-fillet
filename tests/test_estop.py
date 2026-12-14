"""E-STOP rules the operator asked for (2026-11-25):
press -> belt stops and chute holds at once, above everything else; light/fan are not touched;
the fillet being inspected is kept in History as ABORTED but not counted; more presses while latched do nothing;
one tap on Reset (only offered while stopped) goes back to the start; the belt waits for Start line."""
from test_dashboard_tools import CFG, cmd, step

from fishline.sim.runner import build
from fishline.sim.scenarios import FRESH_F


def line_mid_cycle(state="MOVE_TO_CAMERA"):
    world, m = build(CFG, None)
    world.add_fillet(FRESH_F)
    step(world, m, until=lambda: m.state == state, limit=200)
    return world, m


def press_and_release(world, m):
    world.estop = True
    world.step(0.01)
    m.tick()                    # one tick is enough: the check runs before anything else
    world.estop = False


def test_press_latches_on_the_same_tick_and_stops_only_the_belt():
    world, m = line_mid_cycle()
    light_before = m.motor.status.get("light")
    sent_before = len([e for e in m.events.ring if e["status"] == "COMMAND_SENT"])
    press_and_release(world, m)
    assert m.state == "EMERGENCY_STOP" and m.running is False
    step(world, m, until=lambda: m.motor.status.get("belt") == "STOP", limit=3)
    new_cmds = [e["msg"] for e in m.events.ring if e["status"] == "COMMAND_SENT"][sent_before:]
    assert any("BELT STOP" in c for c in new_cmds)
    assert not any("LIGHT" in c or "FAN" in c or "CHUTE" in c for c in new_cmds), new_cmds
    assert m.motor.status.get("light") == light_before


def test_interrupted_fillet_is_kept_as_aborted_but_not_counted():
    world, m = line_mid_cycle("VOC_SAMPLE")
    press_and_release(world, m)
    step(world, m, until=lambda: m.cycle is None, limit=3)
    assert m.last_cycle["status"] == "ABORTED" and m.last_cycle["outcome"] == "ABORTED"
    assert m.counts == {"FRESH": 0, "SPOILED": 0, "REVIEW": 0, "FAILED": 0}


def test_more_presses_while_latched_do_nothing():
    world, m = line_mid_cycle()
    press_and_release(world, m)
    n = m.faults.counts["ESTOP-001"]
    for _ in range(20):
        press_and_release(world, m)
    assert m.faults.counts["ESTOP-001"] == n and m.state == "EMERGENCY_STOP"


def test_reset_only_while_stopped_refused_while_held_then_one_tap_and_wait_for_start():
    world, m = build(CFG, None)
    step(world, m, until=lambda: m.state == "IDLE_READY", limit=200)
    assert cmd(world, m, "reset")[0] is False                 # nothing to reset: the button is not offered
    world.estop = True
    step(world, m, until=lambda: m.state == "EMERGENCY_STOP", limit=1)
    ok, msg = cmd(world, m, "reset")
    assert not ok and "E-STOP" in msg                          # still held down
    world.estop = False
    ok, msg = cmd(world, m, "reset")                           # one tap, no separate acknowledge
    assert ok, msg
    step(world, m, until=lambda: m.state == "IDLE_READY", limit=60)
    world.add_fillet(FRESH_F)                       # fillet on ENTRY after reset
    for _ in range(1000):                                      # 10 s with a fillet waiting on ENTRY
        world.step(0.01)
        m.tick()
    assert m.cycle is None and m.motor.status.get("belt") != "FWD"   # waits for Start line
    assert cmd(world, m, "start")[0]
    step(world, m, until=lambda: m.cycle is not None, limit=30)


def test_estop_resets_do_not_use_up_the_fault_reset_limit():
    world, m = build(CFG, None)
    m.running = False
    step(world, m, until=lambda: m.state == "IDLE_READY", limit=200)
    for i in range(m.faults.max_resets + 3):
        press_and_release(world, m)
        ok, msg = cmd(world, m, "reset")
        assert ok, f"reset {i + 1}: {msg}"
        step(world, m, until=lambda: m.state == "IDLE_READY", limit=60)
