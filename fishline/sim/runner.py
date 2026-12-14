"""Build a simulated line and run scenarios in virtual time.

    python -m fishline sim --list
    python -m fishline sim N02 F07          # run scenarios, print a report
    python -m fishline sim --dashboard      # live demo with the dashboard (real-time)
"""
from .. import config as C
from ..events import EventLog, RecordStore
from ..hw.link import NodeLink
from ..machine import Machine
from .world import SimChute, SimEnv, SimGpio, SimPort, SimVision, World

SIM_DEFAULTS = {"_skip_model_check": True, "logging.dir": "", "voc.warmup_min": 1}

# Calibration used ONLY by simulated scenarios that exercise voc_mode="required".
# These numbers are invented for the simulator and must never be copied to the real config.
SIM_VOC_CAL = {
    "fusion.voc_mode": "required",
    # mq137 R0: 40 kOhm at RL 10 scaled to the measured RL 1.02 (same Rs/R0 ratios)
    "voc.sensors.mq137.r0_kohm": 4.08, "voc.sensors.mq137.fresh_ratio_min": 0.9,
    "voc.sensors.mq137.spoiled_ratio_max": 0.6,
    "voc.sensors.tgs2603.r0_kohm": 30.0, "voc.sensors.tgs2603.fresh_ratio_min": 0.9,
    "voc.sensors.tgs2603.spoiled_ratio_max": 0.6,
}
# with RL=10k, Vc=5: mq137 800 mV -> Rs 52.5k ratio 1.31 (fresh); 2000 mV -> Rs 15k ratio 0.375 (spoiled)
VOC_FRESH = {"mq137": 800, "tgs2603": 1200}
VOC_SPOILED = {"mq137": 2000, "tgs2603": 2600}


def build(config_path, overrides=None, seed=1, store_path=":memory:"):
    extra = {**SIM_DEFAULTS, **(overrides or {})}
    cfg, problems = C.load(config_path, extra=extra)
    world = World(cfg, seed=seed)
    clock = world.clock
    lcfg = cfg["link"]
    motor = NodeLink("motor", SimPort(world.motor), clock, lcfg)
    sensor = NodeLink("sensor", SimPort(world.sensor), clock, lcfg)
    events = EventLog(clock, cfg["logging"]["dir"] or None)
    m = Machine(cfg, problems, clock, motor, sensor, SimGpio(world), SimVision(world), SimEnv(world),
                events, RecordStore(store_path), mode="simulation", chute=SimChute(world))
    return world, m


def run(scn, config_path, dt=0.01, max_t=None):
    """Run one scenario dict; returns a result dict for assertions/reports."""
    world, m = build(config_path, scn.get("config"), seed=scn.get("seed", 1))
    pending = list(scn.get("fillets", []))
    faults = [dict(f) for f in scn.get("faults", [])]
    actions = [dict(a) for a in scn.get("actions", [])]
    max_t = max_t or scn.get("max_t", 120 + 60 * len(pending))
    states_seen, cmd_results = [], []
    stall_until = -1.0
    t = lambda: world.clock.t

    def due(item):
        """'at' absolute time, or 'in_state' (+ optional 'after' seconds in that state)."""
        if "at" in item:
            return t() >= item["at"]
        if m.state == item.get("in_state"):
            item.setdefault("_seen", t())
            return t() - item["_seen"] >= item.get("after", 0)
        return False

    def operator(cmd):
        m.cmdq.put((cmd, {}, box := {"done": _Flag()}))
        cmd_results.append((cmd, m.state, box))

    while t() < max_t:
        for f in faults:
            if not f.get("_on") and due(f):
                f["_on"] = True
                w = f["what"]
                if w == "estop":
                    world.estop = True
                elif w == "extra_fillet":
                    world.add_fillet({"cnn": ("fresh", 0.95), "extra": True})
                elif w == "operator_cmd":
                    operator(f["cmd"])
                elif w == "pi_stall":
                    stall_until = t() + f.get("value", 2.0)
                else:
                    world.faults[w] = f.get("value", True)
        nxt = next((a for a in actions if not a.get("_done")), None)
        if nxt and due(nxt):
            nxt["_done"] = True
            for k in nxt.get("clear_faults", []):
                world.faults.pop(k, None)
            if nxt.get("release_estop"):
                world.estop = False
            if nxt.get("remove_fillets") or nxt.get("remove_extra"):
                for fl in world.on_belt():
                    if nxt.get("remove_fillets") or fl.spec.get("extra"):
                        fl.bin = "REMOVED_BY_OPERATOR"
            for c in nxt.get("cmds", []):
                operator(c)
        if pending and m.state == "IDLE_READY" and m.armed and not world.on_belt():
            world.add_fillet(pending.pop(0))
        world.step(dt)
        if t() < stall_until:
            continue                       # Pi software frozen: no ticks, no heartbeats
        m.tick()
        if not states_seen or states_seen[-1] != m.state:
            states_seen.append(m.state)
        done = not pending and m.state == "IDLE_READY" and not world.on_belt() and m.cycle is None \
            and not actions_left(actions) and all(f.get("_on") for f in faults)
        if (done and t() > 2) or (m.state in ("FAULT", "EMERGENCY_STOP") and not actions_left(actions)
                                  and t() - m.t_state > 2):
            break
    recs = list(reversed(m.store.recent(1000)))
    return {"world": world, "machine": m, "bins": world.binned, "records": recs, "states": states_seen,
            "faults": [f["code"] for f in m.faults.history], "active": [f["code"] for f in m.faults.active],
            "final_state": m.state, "t": world.clock.t,
            "cmd_results": [(c, s, b.get("ok"), b.get("msg")) for c, s, b in cmd_results]}


def actions_left(actions):
    return any(not a.get("_done") for a in actions)


class _Flag:
    def set(self):
        pass
