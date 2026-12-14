"""30 fillets back to back: servo angle at each drop matches the verdict, chute re-homes, cycle repeats. SIMULATED."""
import random
from pathlib import Path

from fishline import config as C
from fishline.sim.runner import SIM_VOC_CAL, VOC_FRESH, VOC_SPOILED, build

CFG = Path(__file__).resolve().parent.parent / "config" / "machine_config.example.toml"
KINDS = {  # fillet spec -> expected bin
    "fresh": ({"cnn": ("fresh", 0.95), "voc_mv": VOC_FRESH}, "FRESH"),
    "spoiled": ({"cnn": ("spoiled", 0.93), "voc_mv": VOC_SPOILED}, "SPOILED"),
    "disagree": ({"cnn": ("fresh", 0.95), "voc_mv": VOC_SPOILED}, "REVIEW"),
    "lowconf": ({"cnn": ("fresh", 0.6), "voc_mv": VOC_FRESH}, "REVIEW"),
}


def test_thirty_fillets_servo_angles_and_repeat():
    rng = random.Random(7)
    plan = [rng.choice(list(KINDS)) for _ in range(30)]
    world, m = build(CFG, SIM_VOC_CAL)
    cfg = m.cfg
    angle = {b: C.get(cfg, f"chute.angle_{b.lower()}") for b in ("FRESH", "SPOILED", "REVIEW")}
    assert angle == {"FRESH": 90, "SPOILED": 60, "REVIEW": 120}

    pending, drop_angles, idle_angles, n_drops = list(plan), [], [], 0
    while world.clock.t < 60 * len(plan):
        if pending and m.state == "IDLE_READY" and m.armed and not world.on_belt():
            idle_angles.append(world.chute_angle)       # chute must be home before each new fillet
            world.add_fillet(KINDS[pending.pop(0)][0])
        world.step(0.01)
        m.tick()
        if len(world.binned) > n_drops:
            n_drops = len(world.binned)
            drop_angles.append(world.chute_angle)
        assert m.state not in ("FAULT", "EMERGENCY_STOP"), [f["code"] for f in m.faults.active]
        if not pending and m.state == "IDLE_READY" and m.cycle is None and not world.on_belt():
            break

    expected = [KINDS[k][1] for k in plan]
    assert [b for _, b in world.binned] == expected
    assert [round(a) for a in drop_angles] == [angle[b] for b in expected]
    assert all(abs(a - 90) < 1e-6 for a in idle_angles) and len(idle_angles) == 30
    assert abs(world.chute_angle - 90) < 1e-6                 # home after the last fillet
    recs = list(reversed(m.store.recent(100)))
    assert len({r["id"] for r in recs}) == 30 and all(r["status"] == "COMPLETE" for r in recs)
    assert [r["cnn"]["confidence"] for r in recs] == [KINDS[k][0]["cnn"][1] for k in plan]
    assert set(expected) == {"FRESH", "SPOILED", "REVIEW"}    # the seed exercises all three outlets
