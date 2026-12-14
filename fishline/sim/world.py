"""Deterministic hardware simulator.

The simulated Arduino nodes speak the real protocol v2 over a fake serial port, so the
Pi's NodeLink, sequence numbers, ACK/retry and heartbeat code run exactly as on the line.
Their behaviour mirrors firmware/motor_node and firmware/sensor_node (interlocks,
heartbeat watchdog, run limits). Geometry/timing values here are SIMULATION assumptions,
not measurements of the real conveyor.
"""
import random

from .. import config as C, protocol

# belt geometry (mm along the belt, SIMULATION ONLY)
POS = {"entry": 50.0, "cnn": 400.0, "voc": 800.0}
BELT_END = 960.0
FILLET_LEN = 150.0
BELT_SPEED = 80.0           # mm/s (sim assumption; centering times must keep the fillet on the station IR)
SERVO_SPEED = 250.0         # deg/s
POSITION_BAND = 2.0         # deg: how close the chute must be for a fillet to land in that bin


class SimClock:
    EPOCH = 1_793_000_000.0

    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def wall(self):
        return self.EPOCH + self.t


class SimPort:
    def __init__(self, node):
        self.node = node

    def write(self, b):
        self.node.receive(b)

    def read_lines(self):
        out, self.node.outbox = self.node.outbox, []
        return out


class Fillet:
    def __init__(self, n, spec):
        self.n, self.spec = n, spec
        self.head = 100.0
        self.bin = None

    @property
    def span(self):
        return self.head - FILLET_LEN, self.head


class World:
    def __init__(self, cfg, seed=1):
        self.cfg = cfg
        self.clock = SimClock()
        self.rng = random.Random(seed)
        self.faults = {}
        self.fillets = []
        self.binned = []
        self.estop = False
        self.chute_angle = float(C.get(cfg, "chute.angle_fresh"))
        self.chute_target = self.chute_angle
        self.motor = SimMotorNode(self)
        self.sensor = SimSensorNode(self)

    # ------------------------------------------------------------ physics
    def on_belt(self):
        return [f for f in self.fillets if f.bin is None]

    def add_fillet(self, spec):
        f = Fillet(len(self.fillets) + 1, spec)
        self.fillets.append(f)
        return f

    def ir(self):
        out = {}
        for name, x in POS.items():
            out[name] = any(lo <= x <= hi for f in self.on_belt() for lo, hi in [f.span])
            if self.faults.get(f"ir_stuck_{name}"):
                out[name] = True
        if C.get(self.cfg, "pins.pi.exit_ir") >= 0:
            out["exit"] = any(self.clock.t - t < 0.3 for t in getattr(self, "drops", []))
        return out

    def fillet_at(self, name):
        x = POS[name]
        for f in self.on_belt():
            lo, hi = f.span
            if lo <= x <= hi:
                return f
        return None

    def step(self, dt):
        self.clock.t += dt
        t = self.clock.t
        self.motor.step(t)
        self.sensor.step(t)
        powered = not self.estop            # the E-STOP contact cuts motor + servo supply in hardware
        if powered and self.motor.belt == "FWD" and not self.faults.get("belt_jam") \
                and not self.faults.get("belt_motor_unpowered"):
            for f in self.on_belt():
                f.head += BELT_SPEED * dt
                if f.head - FILLET_LEN / 2 > BELT_END:
                    f.bin = self.outlet() or "JAM"
                    self.binned.append((f.n, f.bin))
                    self.drops = getattr(self, "drops", []) + [t]
        if powered and not self.faults.get("servo_dead"):
            target = self.chute_target
            step = SERVO_SPEED * dt
            if abs(target - self.chute_angle) <= step:
                self.chute_angle = target
            else:
                self.chute_angle += step if target > self.chute_angle else -step

    def outlet(self):
        """Where the chute physically points: the simulator knows this, the machine does not."""
        for n in ("fresh", "review", "spoiled"):
            if abs(self.chute_angle - C.get(self.cfg, f"chute.angle_{n}")) <= POSITION_BAND:
                return n.upper()
        return None

    def voc_mv(self):
        """One sample per enabled sensor, in firmware channel order."""
        f = self.fillet_at("voc")
        out = []
        for name, _ in C.enabled_sensors(self.cfg):
            if self.faults.get(f"{name}_open"):
                out.append(0)
                continue
            if self.faults.get(f"{name}_short"):
                out.append(5000)
                continue
            if self.faults.get(f"{name}_stuck"):
                out.append(1234)
                continue
            base = {"mq137": 800.0, "tgs2603": 1200.0}.get(name, 1000.0)
            if f is not None:
                base = f.spec.get("voc_mv", {}).get(name, base)
            out.append(int(base + self.rng.gauss(0, 6)))
        return out


class _Node:
    fw = "?"

    def __init__(self, world):
        self.w = world
        self.outbox = []
        self.boot = 1
        self.boot_t = 0.0
        self._reset()

    def _reset(self):
        self.last_seq = 0
        self.last_reply = []
        self.last_rx = None
        self.hb_seen = False               # watchdog arms on the first HB, not on HELLO
        self.hb_lost = False
        self.nseq = 0

    def fault(self, k):
        return self.w.faults.get(f"{self.fw}_{k}")

    def out(self, typ, *args, seq=None):
        if seq is None:
            self.nseq = self.nseq % 65535 + 1
            seq = self.nseq
        frame = protocol.encode(seq, typ, *args)
        self.outbox.append(frame)
        if self.fault("duplicate_frames"):
            self.outbox.append(frame)
        return frame

    def receive(self, b):
        if self.fault("dead"):
            return
        m = protocol.decode(b)
        if m is None:
            return
        self.last_rx = self.w.clock.t
        seq, typ, a = m["seq"], m["type"], m["args"]
        if typ == "HB" and seq == 0:
            self.hb_seen = True
            if self.hb_lost:
                return                        # stays latched until HELLO
            self.out("ST", *self.status())
            return
        if typ == "HELLO":
            self.safe()                            # mirrors firmware: HELLO starts from a safe state
            self._reset()
            self.last_rx = self.w.clock.t
            self.out("HELLO", f"fw={self.fw}", "ver=2.0.0-sim", "proto=2",
                     f"cfg={self.w.faults.get(self.fw + '_cfg_hash') or C.firmware_hash(self.w.cfg, self.fw)}",
                     f"boot={self.boot}", seq=seq)
            return
        if seq == self.last_seq:
            self.outbox.extend(self.last_reply)   # duplicate: repeat reply, do not act again
            return
        if seq == 0:
            return
        safe = len(a) >= 1 and a[0] in ("STOP", "OFF")      # mirrors firmware isSafeCommand()
        if seq < self.last_seq and self.last_seq - seq < 30000 and not safe:
            self.out("NAK", typ, "out_of_order", seq=seq)
            return
        if seq > self.last_seq or self.last_seq - seq >= 30000:
            self.last_seq = seq
        if self.fault("drop_acks"):
            self.handle(typ, a)
            self.last_reply = []
            return
        reason = self.handle(typ, a)
        reply = protocol.encode(seq, "ACK", typ) if reason is None else protocol.encode(seq, "NAK", typ, reason)
        self.last_reply = [reply]
        self.outbox.append(reply)
        if self.fault("duplicate_frames"):
            self.outbox.append(reply)

    def watchdog(self, t):
        if self.hb_seen and not self.hb_lost and t - self.last_rx > C.get(self.w.cfg, "link.node_timeout_ms") / 1000:
            self.hb_lost = True
            self.safe()
            self.out("EVT", "HB_LOST")
        if self.fault("reboot") and not getattr(self, "_rebooted", False):
            self._rebooted = True
            self.boot += 1
            self.boot_t = t
            self.safe()
            self._reset()
            self.out("EVT", "BOOT", self.boot)

    def uptime(self):
        return self.w.clock.t - self.boot_t


class SimMotorNode(_Node):
    fw = "motor"

    def _reset(self):
        super()._reset()
        self.belt = "STOP"
        self.light = 0
        self.belt_t = self.light_t = 0.0

    def safe(self):
        self.belt, self.light = "STOP", 0      # servo holds position

    def status(self):
        return (f"belt={self.belt}", f"light={self.light}",
                f"hb_lost={int(self.hb_lost)}", f"up={int(self.uptime())}", f"boot={self.boot}")

    def handle(self, typ, a):
        t = self.w.clock.t
        if self.hb_lost:
            return "hb_lost"
        if typ == "BELT":
            if a[:1] == ["STOP"]:
                self.belt = "STOP"
                return None
            if a[:1] == ["FWD"]:
                if len(a) > 1 and not (a[1].isdigit() and 31 <= int(a[1]) <= 4000):
                    return "bad_speed"              # same check as the firmware
                self.belt, self.belt_t = "FWD", t
                return None
            return "bad_arg"
        if typ == "LIGHT":
            self.light = 1 if a[:1] == ["ON"] else 0
            self.light_t = t
            return None
        return "unknown"

    def step(self, t):
        self.watchdog(t)
        if self.belt == "FWD" and t - self.belt_t > C.get(self.w.cfg, "conveyor.max_belt_run_s"):
            self.belt = "STOP"
            self.out("EVT", "BELT_LIMIT")
        if self.light and t - self.light_t > C.get(self.w.cfg, "relays.light.max_on_s"):
            self.light = 0
            self.out("EVT", "LIGHT_LIMIT")


class SimSensorNode(_Node):
    fw = "sensor"

    def __init__(self, world):
        super().__init__(world)
        # heaters assumed powered long enough unless a scenario says otherwise
        self.boot_t = -C.get(world.cfg, "voc.warmup_min") * 60 - 1

    def _reset(self):
        super()._reset()
        self.fan = 0
        self.sampling = None

    def safe(self):
        self.fan = 1 if C.get(self.w.cfg, "relays.fan.fault_state") == "on" else 0
        self.sampling = None

    def status(self):
        return f"fan={self.fan}", f"hb_lost={int(self.hb_lost)}", f"up={int(self.uptime())}", f"boot={self.boot}"

    def handle(self, typ, a):
        if self.hb_lost:
            return "hb_lost"
        if typ == "FAN":
            self.fan = 1 if a[:1] == ["ON"] else 0
            return None
        if typ == "SAMPLE":
            try:
                n, interval, token = int(a[0]), int(a[1]), a[2]
            except (IndexError, ValueError):
                return "bad_arg"
            if self.sampling:
                return "busy"
            self.sampling = {"n": n, "i": 0, "dt": interval / 1000, "next": self.w.clock.t, "token": token}
            return None
        return "unknown"

    def step(self, t):
        self.watchdog(t)
        s = self.sampling
        if s and t >= s["next"]:
            stall = self.w.faults.get("sensor_sample_stall")
            if stall is not None and s["i"] >= stall:
                return
            s["i"] += 1
            s["next"] += s["dt"]
            self.out("S", s["token"], s["i"], int(t * 1000), *self.w.voc_mv())
            if s["i"] >= s["n"]:
                self.out("EVT", "SAMPLE_DONE", s["token"])
                self.sampling = None


class SimChute:
    """Same interface as hw.real.PiChute: the servo signal now comes from a Pi GPIO, not the motor node."""
    def __init__(self, world):
        self.w = world

    def move(self, angle, pos=None):
        if self.w.faults.get("chute_gpio_fail"):
            raise RuntimeError("GPIO write failed (simulated)")
        stall = self.w.faults.get("servo_stall")   # stalls half-way between where it is and the target
        self.w.chute_target = (float(angle) + self.w.chute_angle) / 2 if stall else float(angle)
        return int(544 + 1856 * angle / 180)

    def close(self):
        pass


class SimGpio:
    def __init__(self, world):
        self.w = world

    def ir(self):
        return self.w.ir()

    def estop(self):
        return self.w.estop


class SimEnv:
    def __init__(self, world):
        self.w = world

    def read(self):
        if self.w.faults.get("env_fail"):
            return None, None, "I2C read failed (simulated)"
        if self.w.faults.get("env_range"):
            return 85.0, 70.0, None
        return 28.5, 72.0, None


class SimVision:
    """Same interface as vision.client.VisionClient."""

    def __init__(self, world, ready_after=1.0, inference_s=0.8):
        self.w = world
        self.ready_after, self.inference_s = ready_after, inference_s
        self.started_at = None
        self.queue = []          # (due_time, msg)

    def start(self):
        self.started_at = self.w.clock.t

    def status(self):
        f = self.w.faults
        if self.started_at is None:
            return "stopped", "", None
        if f.get("camera_missing"):
            return "failed", "no working webcam (simulated)", "CAM-001"
        if f.get("model_missing"):
            return "failed", "model file not found (simulated)", "CNN-001"
        if self.w.clock.t - self.started_at < self.ready_after:
            return "starting", "", None
        return "ready", "", None

    def request(self, cycle_id):
        t, f = self.w.clock.t, self.w.faults
        fil = self.w.fillet_at("cnn")
        spec = fil.spec if fil else {}
        if f.get("crash"):
            self.queue.append((t + 0.1, {"type": "crashed", "detail": "worker exited rc=-9 (simulated)"}))
            return
        if f.get("capture_timeout"):
            return
        if f.get("blank_image"):
            self.queue.append((t + 0.3, {"type": "captured", "cycle": cycle_id, "ok": False, "code": "CAM-003",
                                         "detail": "too dark: mean 3.1 < 30"}))
            return
        self.queue.append((t + 0.3, {"type": "captured", "cycle": cycle_id, "ok": True,
                                     "path": f"captures/raw/{cycle_id}.jpg", "stats": {"mean": 120.0, "sharpness": 150.0}}))
        if f.get("inference_timeout"):
            return
        due = t + 0.3 + (20 if f.get("inference_slow") else self.inference_s)
        if f.get("inference_exception"):
            self.queue.append((due, {"type": "result", "cycle": cycle_id, "ok": False, "detail": "ValueError (simulated)"}))
            return
        label, conf = spec.get("cnn", ("fresh", 0.95))
        if f.get("unknown_label"):
            label = "bruised"
        anomaly = {"verdict": spec.get("anomaly", "clean")} if label == "fresh" else {"verdict": "not_run"}
        self.queue.append((due, {"type": "result", "cycle": cycle_id, "ok": True, "label": label, "index": 0,
                                 "confidence": conf, "probs": [conf, 1 - conf], "duration_s": self.inference_s,
                                 "anomaly": anomaly}))

    def poll(self):
        t = self.w.clock.t
        due = [m for d, m in self.queue if d <= t]
        self.queue = [(d, m) for d, m in self.queue if d > t]
        return due

    def stop(self):
        self.started_at = None
