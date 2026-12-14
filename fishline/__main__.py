"""Command line.

    python -m fishline check-config [--config FILE]     validate the config, print every problem
    python -m fishline run [--config FILE]               real machine + dashboard (on the Raspberry Pi)
    python -m fishline sim --list                        list simulated scenarios
    python -m fishline sim N02 F07 ...                   run scenarios, print a report
    python -m fishline sim --dashboard [--port 8080]     real-time simulated line with the dashboard
    python -m fishline bench sensors|chute|belt|light    test one real part at a time (see fishline/bench.py)
"""
import argparse
import itertools
import signal
import sys
import time
from pathlib import Path

from . import config as C

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CFG = ROOT / "config" / "machine_config.toml"
EXAMPLE_CFG = ROOT / "config" / "machine_config.example.toml"


def _cfg_path(p):
    if p:
        return Path(p)
    return DEFAULT_CFG if DEFAULT_CFG.exists() else EXAMPLE_CFG


def check_config(args):
    path = _cfg_path(args.config)
    cfg, problems = C.load(path, ROOT / "config" / "operator_overrides.json")
    print(f"{path}: {'OK' if not problems else f'{len(problems)} problem(s)'}")
    for k, r in problems:
        print(f"  CFG-001 {k}: {r}")
    if not problems:
        for node in ("motor", "sensor"):
            print(f"  firmware hash {node}: {C.firmware_hash(cfg, node)}")
    return 1 if problems else 0


class _DeadChute:
    """Stands in for a chute GPIO that could not be claimed -> every move raises ACT-002 with the reason."""

    def __init__(self, reason):
        self.reason = reason

    def move(self, angle, pos=None):
        raise RuntimeError(self.reason)

    def close(self):
        pass


class _DeadPort:
    """Stands in for a serial port that could not be opened -> COM-001 names it."""

    def write(self, b):
        pass

    def read_lines(self):
        return []


def run_hardware(args):
    from .dashboard.server import Dashboard
    from .events import EventLog, RecordStore
    from .hw.link import NodeLink
    from .hw.real import Bme680, MotorChute, PiChute, PiGpio, SerialPort, WallClock
    from .machine import Machine
    from .vision.client import VisionClient

    path = _cfg_path(args.config)
    overrides = ROOT / "config" / "operator_overrides.json"
    cfg, problems = C.load(path, overrides)
    clock = WallClock()
    links = {}
    for name in ("motor", "sensor"):
        try:
            port = SerialPort(C.get(cfg, f"nodes.{name}.port"), C.get(cfg, "link.baud"))
        except Exception as e:          # COM-001 will be raised by self-test with the port name
            print(f"[{name}] cannot open serial port: {e}")
            port = _DeadPort()
        links[name] = NodeLink(name, port, clock, cfg["link"])
    logdir = C.resolve_path(cfg, C.get(cfg, "logging.dir"))
    events = EventLog(clock, logdir, C.get(cfg, "logging.rotate_mb"), C.get(cfg, "logging.keep_files"))
    store = RecordStore(str(C.resolve_path(cfg, C.get(cfg, "logging.db"))))
    try:
        pin = C.get(cfg, "pins.pi.chute_servo")
        chute = MotorChute(links["motor"], C.get(cfg, "pins.motor_node.servo")) if pin == -1 else PiChute(pin)
    except Exception as e:              # ACT-002 names the pin and this reason on the first move
        print(f"[chute] cannot claim the servo GPIO: {e}")
        chute = _DeadChute(f"{type(e).__name__}: {e}")
    m = Machine(cfg, problems, clock, links["motor"], links["sensor"], PiGpio(cfg["pins"]["pi"]), VisionClient(cfg),
                Bme680(C.get(cfg, "environment.bme680_bus"), C.get(cfg, "environment.bme680_address")), events, store, mode="hardware",
                chute=chute)
    dash = Dashboard(m, path, overrides, C.get(cfg, "dashboard.bind"), C.get(cfg, "dashboard.port"),
                     C.get(cfg, "dashboard.update_ms")).serve_background()
    print(f"dashboard: http://<pi-address>:{dash.port}/   (Ctrl+C to stop)")
    from .cloud import CloudPublisher
    cloud = CloudPublisher(cfg["cloud"], m.snapshot)
    cloud.start()
    stop = []
    signal.signal(signal.SIGTERM, lambda *a: stop.append(1))
    try:
        while not stop:
            m.tick()
            time.sleep(0.01)
    except KeyboardInterrupt:
        pass
    finally:
        cloud.stop()
        # leave the machine in its safe state on exit (the nodes' heartbeat watchdog is the backstop)
        for typ, arg, link in (("BELT", "STOP", m.motor), ("LIGHT", "OFF", m.motor), ("FAN", "OFF", m.sensor)):
            try:
                link.send(typ, arg)
            except Exception:
                pass
        m.vision.stop()
        chute.close()                   # pulses stop: the servo goes limp where it is
        events.emit("INFO", "machine", "orchestrator stopped")


def run_sim(args):
    from .sim.runner import VOC_FRESH, VOC_SPOILED, build, run
    from .sim.scenarios import BY_ID, SCENARIOS
    path = _cfg_path(args.config) if args.config else EXAMPLE_CFG
    if args.list:
        for s in SCENARIOS:
            print(f"{s['id']:<5} {s['desc']}")
        return 0
    if args.dashboard:
        from .dashboard.server import Dashboard
        world, m = build(path, {"logging.dir": ""})
        dash = Dashboard(m, path, ROOT / "config" / "operator_overrides.sim.json", "127.0.0.1", args.port,
                         C.get(m.cfg, "dashboard.update_ms")).serve_background()
        print(f"SIMULATED line: http://127.0.0.1:{dash.port}/   (Ctrl+C to stop)")
        demo = itertools.cycle([{"cnn": ("fresh", 0.95), "voc_mv": VOC_FRESH},
                                {"cnn": ("spoiled", 0.91), "voc_mv": VOC_SPOILED},
                                {"cnn": ("fresh", 0.66), "voc_mv": VOC_FRESH},
                                {"cnn": ("fresh", 0.97), "voc_mv": VOC_FRESH, "anomaly": "flag_for_inspection"}])
        try:
            while True:
                if m.state == "IDLE_READY" and m.armed and m.running and not world.on_belt():
                    world.add_fillet(next(demo))
                world.step(0.02)
                m.tick()
                time.sleep(0.02 / args.speed)
        except KeyboardInterrupt:
            return 0
    ids = args.ids or [s["id"] for s in SCENARIOS]
    failed = 0
    for i in ids:
        scn = BY_ID.get(i)
        if not scn:
            print(f"unknown scenario {i}")
            failed += 1
            continue
        r = run(scn, path)
        bins = [b for _, b in r["bins"]]
        print(f"{i:<5} {scn['desc']}\n      final={r['final_state']} bins={bins} faults={sorted(set(r['faults']))} "
              f"records={[(x['id'], x['status'], x['outcome']) for x in r['records']]} t={r['t']:.1f}s (virtual)")
    return 1 if failed else 0


def bench_cmd(args):
    from . import bench
    cfg, problems = C.load(_cfg_path(args.config), ROOT / "config" / "operator_overrides.json")
    if problems:
        return check_config(args)
    bench.run(cfg, args.what, args.value)
    return 0


def main():
    ap = argparse.ArgumentParser(prog="fishline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check-config")
    p.add_argument("--config")
    p = sub.add_parser("run")
    p.add_argument("--config")
    p = sub.add_parser("bench", help="test one real part at a time")
    p.add_argument("what", choices=["all", "sensors", "chute", "belt", "light", "demo"])
    p.add_argument("value", nargs="?", default=None)
    p.add_argument("--config")
    p = sub.add_parser("sim")
    p.add_argument("ids", nargs="*")
    p.add_argument("--config")
    p.add_argument("--list", action="store_true")
    p.add_argument("--dashboard", action="store_true")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--speed", type=float, default=1.0, help="dashboard sim speed-up factor")
    a = ap.parse_args()
    sys.exit({"check-config": check_config, "run": run_hardware, "sim": run_sim, "bench": bench_cmd}[a.cmd](a) or 0)


if __name__ == "__main__":
    main()
