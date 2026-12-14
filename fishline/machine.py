"""The machine: one tick-driven state machine owned by the Pi (docs/STATE_MACHINE.md).

No sleeps: every wait is a timer on the injected clock, so the simulator runs the exact
same code in virtual time. Hardware is reached only through the interfaces passed in:
  motor, sensor : NodeLink          gpio  : .ir() -> {entry,cnn,voc[,exit]: bool}, .estop() -> bool
  vision        : .start() .status() .request(cycle_id) .poll() .stop()
  env           : .read() -> (temp_c, rh, error)
"""
import collections
import copy
import queue
import threading

from . import config as C, fusion, voc
from .faults import FaultManager

STAGES = ["detected", "camera", "capture", "cnn", "voc_station", "voc_sampling", "decision",
          "separator", "discharge", "complete"]
STATE_STAGE = {"FILLET_DETECTED": "detected", "MOVE_TO_CAMERA": "camera", "CAMERA_LIGHT_ON": "capture",
               "CAMERA_SETTLE": "capture", "CAPTURE_IMAGE": "capture", "CNN_INFERENCE": "cnn",
               "CAMERA_RESULT_VALIDATION": "cnn", "MOVE_TO_VOC": "voc_station", "VOC_PRE_PURGE": "voc_sampling",
               "VOC_SENSOR_STABILIZE": "voc_sampling", "VOC_SAMPLE": "voc_sampling", "VOC_POST_PURGE": "voc_sampling",
               "VOC_RESULT_VALIDATION": "voc_sampling", "DECISION_FUSION": "decision",
               "MOVE_TO_SORT_POSITION": "separator", "SORT_DISCHARGE": "discharge", "VERIFY_SORT": "discharge",
               "RETURN_TO_HOME": "complete", "CYCLE_COMPLETE": "complete"}
IN_CYCLE = set(STATE_STAGE)
ENTRY_DROPOUT_S = 1.0   # ENTRY must stay clear this long during the safety hold before the cycle is cancelled


class Debounce:
    def __init__(self, ms):
        self.ms = ms / 1000
        self.stable = False
        self.raw = False
        self.since = 0.0
        self.rose = False

    def update(self, raw, now):
        self.rose = False
        if raw != self.raw:
            self.raw, self.since = raw, now
        if raw != self.stable and now - self.since >= self.ms:
            self.stable = raw
            self.rose = raw
        return self.stable


HOME = "FRESH"                         # the chute rests at the FRESH outlet between fillets

class Machine:
    def __init__(self, cfg, cfg_problems, clock, motor, sensor, gpio, vision, env, events, store, mode="hardware",
                 chute=None):
        self.cfg, self.clock = cfg, clock
        self.chute = chute              # servo signal from a Pi GPIO (hw.real.PiChute / sim SimChute)
        self.chute_move = None          # (position, t0) while the travel time runs
        self.chute_status = "NONE"      # NONE until the first move, MOVING, or the last commanded position
        self.motor, self.sensor, self.gpio, self.vision, self.env = motor, sensor, gpio, vision, env
        self.events, self.store, self.mode = events, store, mode
        self.faults = FaultManager(clock, C.get(cfg, "faults.max_resets_per_hour", 5))
        self.cfg_problems = cfg_problems
        self.lock = threading.RLock()
        self.cmdq = queue.Queue()
        self.state, self.phase, self.t_state, self.t_phase = "BOOT", None, clock.now(), clock.now()
        self.data = {}                  # per-state scratch
        self.running = True             # operator start/stop
        self.armed = True
        self.clear_since = None
        self.cycle = None
        self.last_cycle = None
        self.counts = {"FRESH": 0, "SPOILED": 0, "REVIEW": 0, "FAILED": 0}
        self.ir = {}
        self.manual_pos = None          # manual_ir mode: where the operator says the fillet is (entry/cnn/voc)
        self.estop = False
        self.chute_expected = None      # last position commanded and finished (never physically proven)
        self.fan_off_at = None
        self.bg_cmds = []               # (link, seq, fault_code, ctx) for fire-and-check commands
        self.sample_token = 0
        self.samples = []
        self.vbuf = []
        self.safe_cmds = []
        self.env_last = {}
        self.warmup_left_min = None
        self.pending_cfg = None
        self.notes = collections.deque(maxlen=20)
        self.ops = collections.deque(maxlen=20)   # warnings shown on the dashboard
        self.warned = set()
        self.cfg_hash = C.config_hash(cfg)
        self.tool = None                # last/current dashboard test: {name, label, motion, status, lines, ...}
        self.tool_gen = None            # its step generator while it runs (one test at a time)
        self.tool_token, self.tool_samples, self.tool_done, self.tool_n = None, [], False, 0

    # ================================================================ plumbing
    def now(self):
        return self.clock.now()

    def tick(self):
        with self.lock:
            now = self.now()
            self.estop = self.gpio.estop()
            # E-STOP outranks everything: checked before commands, tests and the sequence. Once latched, more
            # presses do nothing until the operator resets. (BOOT is skipped so the config check still runs first.)
            if self.estop and self.state not in ("BOOT", "EMERGENCY_STOP"):
                self._send_safe_stop()
                self.running = False        # reset never restarts the belt by itself: the operator presses Start line
                self._fault("ESTOP-001")
            self._process_commands()
            self._chute_poll(now)
            for link in (self.motor, self.sensor):
                link.poll()
                for note in link.take("protocol_notes"):
                    self._warn("COM-004", node=link.name, detail=f"{link.name}: {note}")
            self._read_inputs(now)
            self._node_messages()
            self._bg(now)
            self._run_tool()
            if self.state not in ("BOOT", "FAULT", "EMERGENCY_STOP"):
                self._global_checks(now)
            getattr(self, "_s_" + self.state.lower())(now)

    def _enter(self, state):
        if state == self.state and state in ("FAULT", "EMERGENCY_STOP"):
            return
        old = self.state
        self.state, self.phase, self.data = state, None, {}
        self.t_state = self.t_phase = self.now()
        if self.cycle and state in STATE_STAGE:
            stage = STATE_STAGE[state]
            st = self.cycle["stages"].setdefault(stage, {"status": "active", "start": self.now()})
            for name, s in self.cycle["stages"].items():
                if name != stage and s["status"] == "active":
                    s.update(status="done", end=self.now())
            st["status"] = "active"
        self.events.emit("INFO", "machine", f"{old} -> {state}", state=state, cycle_id=self._cid())

    def _set_phase(self, phase):
        self.phase, self.t_phase = phase, self.now()

    def _cid(self):
        return self.cycle["id"] if self.cycle else None

    def _ev(self, status, component, msg, **kw):
        return self.events.emit(status, component, msg, state=self.state, cycle_id=self._cid(), **kw)

    def _fault(self, code, **ctx):
        d = self.faults.raise_(code, cycle_id=self._cid(), **ctx)
        self._ev("FAULT", d["component"], f"{code}: {d['observed']}", fault=code, severity=d["severity"])
        if self.cycle is not None:
            self.cycle["faults"].append({"code": code, "severity": d["severity"], "component": d["component"],
                                         "observed": d["observed"]})
        if d["latched"]:
            self._enter("EMERGENCY_STOP" if code == "ESTOP-001" else "FAULT")
        return d

    def _warn(self, code, once_key=None, **ctx):
        """Non-latched fault: logged, attached to the cycle, shown on the dashboard."""
        if once_key is not None:
            if once_key in self.warned:
                return None
            self.warned.add(once_key)
        d = self._fault(code, **ctx)
        self.ops.append(d)
        return d

    def _angle(self, pos):
        return C.get(self.cfg, f"chute.angle_{pos.lower()}")

    def _chute_cmd(self, pos, component="chute servo", msg=None):
        """Point the chute at an outlet. Open loop: 'done' later means only that chute.travel_ms has passed."""
        angle = self._angle(pos)
        try:
            us = self.chute.move(angle, pos=pos)
        except Exception as e:          # GPIO busy / lgpio missing / motor node offline: the chute did not get a signal
            self.chute_move, self.chute_status = None, "NONE"
            self._fault("ACT-002", target=pos, detail=f"{type(e).__name__}: {e}", pin=self._chute_where())
            return False
        self.chute_move, self.chute_status = (pos, self.now()), "MOVING"
        self._ev("COMMAND_SENT", component, msg or f"CHUTE {pos} {angle} deg ({us} us on {self._chute_where()})",
                 command="CHUTE", target=f"{pos},{angle}", node="pi")
        return True

    def _chute_where(self):
        return getattr(self.chute, "where", None) or f"GPIO{C.get(self.cfg, 'pins.pi.chute_servo')}"

    def _chute_poll(self, now):
        why = self.chute_move and getattr(self.chute, "refused", lambda: None)()
        if why:                         # the motor node refused or never got the move: the chute did not turn
            pos = self.chute_move[0]
            self.chute_move, self.chute_status = None, "NONE"
            self._fault("ACT-002", target=pos, detail=f"motor node answered {why}", pin=self._chute_where())
            return
        if self.chute_move and now - self.chute_move[1] >= C.get(self.cfg, "chute.travel_ms") / 1000:
            pos, t0 = self.chute_move
            self.chute_move, self.chute_status = None, pos
            self.data.setdefault("chute_evt", []).append((pos, int((now - t0) * 1000)))

    def _cmd(self, link, typ, *args, component=None, msg=None):
        seq = link.send(typ, *args)
        self._ev("COMMAND_SENT", component or link.name, msg or " ".join([typ, *map(str, args)]),
                 command=typ, target=",".join(map(str, args)), node=link.name, seq=seq)
        return seq

    def _wait(self, link, seq, fault_code, **ctx):
        """None while pending; True when ACKed; False after raising the fault."""
        r = link.result(seq)
        if r is None:
            return None
        if r == "ack":
            return True
        if r == "timeout":
            if fault_code in ("FAN-002", "REL-002"):
                self._fault(fault_code, **ctx)
            else:
                self._fault("COM-002", node=link.name, detail=f"no ACK for {ctx.get('cmd', '?')} after retries")
        else:
            reason = r[4:]
            if reason == "estop":
                self._fault("ESTOP-001")
            elif fault_code == "MOT-003":
                self._fault("MOT-003", reason=reason, **ctx)
            else:
                self._fault("COM-002", node=link.name, detail=f"{ctx.get('cmd', '?')} refused: {reason}")
        return False

    def _bg(self, now):
        if self.fan_off_at is not None and now >= self.fan_off_at:
            self.fan_off_at = None
            seq = self._cmd(self.sensor, "FAN", "OFF", component="VOC fan", msg="post-purge done: FAN OFF")
            self.bg_cmds.append((self.sensor, seq, "FAN-002", {"cmd": "OFF"}))
        for item in list(self.bg_cmds):
            link, seq, code, ctx = item
            r = link.result(seq)
            if r is None:
                continue
            self.bg_cmds.remove(item)
            if r != "ack" and self.state not in ("FAULT", "EMERGENCY_STOP"):
                self._fault(code, **ctx)

    # ================================================================ inputs
    def _read_inputs(self, now):
        if self._manual_ir():
            raw = {k: self.manual_pos == k for k in ("entry", "cnn", "voc")}
        else:
            raw = self.gpio.ir()
        db = C.get(self.cfg, "conveyor.debounce_ms")
        for k, v in raw.items():
            self.ir.setdefault(k, Debounce(db)).update(v, now)

    def _manual_ir(self):
        return C.get(self.cfg, "pins.pi.manual_ir", False)

    def _ir_taps(self):
        """Manual taps that make sense now; others are refused instead of tripping TRK-001 like a real sensor."""
        if not self._manual_ir() or self.tool_gen is not None:
            return []
        if self.state == "IDLE_READY":
            return ["entry", "clear"] if self.manual_pos is None else ["clear"]
        if self.state == "FILLET_DETECTED":
            return ["clear"]                # lifting the fillet during the safety hold cancels the cycle
        if self.state == "MOVE_TO_CAMERA" and self.phase in ("start", "seek"):
            return ["cnn"]
        if self.state == "MOVE_TO_VOC" and self.phase in ("start", "seek"):
            return ["voc"]
        if self.state in IN_CYCLE:
            return []
        return ["clear"]                    # SELF_TEST / FAULT / E-STOP: only "belt is clear"

    def _active(self, name):
        d = self.ir.get(name)
        return bool(d and d.stable)

    def _rose(self, name):
        d = self.ir.get(name)
        return bool(d and d.rose)

    def _node_messages(self):
        for m in self.motor.take("inbox"):
            a = m["args"]
            if m["type"] == "EVT" and a:
                if a[0] == "CHUTE" and len(a) > 3:   # servo on the motor node: the pulse it is really putting out
                    self._ev("DATA_RECEIVED", "chute servo", f"Arduino output {a[1]}: " + " ".join(a[3:]))
                elif a[0] == "HB_LOST":
                    self._fault("COM-005", node="motor")
                elif a[0] in ("BELT_LIMIT", "LIGHT_LIMIT"):
                    self._ev("INFO", "motor node", f"node enforced {a[0]}")
        for m in self.sensor.take("inbox"):
            a = m["args"]
            if m["type"] == "S" and a and self.tool_token and a[0] == self.tool_token:
                try:
                    self.tool_samples.append([int(x) for x in a[3:]])
                except ValueError:
                    pass
            elif m["type"] == "S":
                if len(a) >= 3 and a[0] == str(self.sample_token) and self.state in ("VOC_SAMPLE",):
                    try:
                        self.samples.append([int(x) for x in a[3:]])
                    except ValueError:
                        self._warn("COM-004", detail=f"sensor: unparsable sample {a}")
                else:
                    self._warn("COM-004", detail=f"sensor: sample for token {a[0] if a else '?'} discarded (stale)")
            elif m["type"] == "EVT" and a:
                if a[0] == "SAMPLE_DONE":
                    if self.tool_token and a[1:2] == [self.tool_token]:
                        self.tool_done = True
                    elif a[1:2] == [str(self.sample_token)]:
                        self.data["sample_done"] = True
                elif a[0] == "HB_LOST":
                    self._fault("COM-005", node="sensor")
        for link in (self.motor, self.sensor):
            for old, new in link.take("boot_changes"):
                if self.state not in ("BOOT", "SELF_TEST"):
                    self._fault("COM-003", node=link.name, old=old, new=new)

    def _global_checks(self, now):
        if self.state != "SELF_TEST":
            for link in (self.motor, self.sensor):
                if not link.alive():
                    self._fault("COM-002", node=link.name,
                                detail=f"no status from {link.name} node for {link.alive_timeout * 1000:.0f} ms")
                    return
                if link.status.get("hb_lost") == "1":
                    self._fault("COM-005", node=link.name)
                    return
        if self.cycle and now - self.cycle["t0"] > C.get(self.cfg, "faults.max_cycle_s"):
            self._fault("SEQ-001", limit=C.get(self.cfg, "faults.max_cycle_s"), state=self.state)

    def _unexpected_edges(self, allowed):
        """Once a cycle has started it runs to the end: an extra IR signal
        (fillet re-triggering ENTRY as it leaves, a bounce at CAMERA before GAS) is logged, never a stop."""
        for name in ("entry", "cnn", "voc", "exit"):
            if name not in allowed and self._rose(name):
                self._ev("INFO", name.upper() + "_IR", f"extra signal ignored during {self.state} (cycle continues)")
        return False

    def _send_safe_stop(self):
        if self.motor.alive():
            self._cmd(self.motor, "BELT", "STOP", component="belt", msg="BELT STOP (safety)")

    # ================================================================ commands from dashboard
    def command(self, name, timeout=2.0, **kw):
        """Thread-safe; returns (ok, message). The machine decides, never the dashboard."""
        box = {"done": threading.Event()}
        self.cmdq.put((name, kw, box))
        if not box["done"].wait(timeout):
            return False, "machine did not respond"
        return box["ok"], box["msg"]

    def _process_commands(self):
        while True:
            try:
                name, kw, box = self.cmdq.get_nowait()
            except queue.Empty:
                return
            ok, msg = self._do_command(name, kw)
            if not ok:
                self._ev("INFO", "dashboard", f"OPS-001: command '{name}' refused in {self.state}: {msg}")
            else:
                self._ev("INFO", "dashboard", f"operator: {name} -> {msg}")
            box.update(ok=ok, msg=msg)
            box["done"].set()

    def _do_command(self, name, kw):
        if name == "start":
            if self.state in ("FAULT", "EMERGENCY_STOP"):
                return False, "line is faulted — acknowledge and reset first"
            self.running = True
            return True, "line enabled: next fillet on ENTRY starts a cycle"
        if name == "ir":
            if not self._manual_ir():
                return False, "real IR sensors are in use (pins.pi.manual_ir = false)"
            pos = kw.get("arg")
            if pos not in ("entry", "cnn", "voc", "clear"):
                return False, f"unknown position {pos!r}"
            ok = self._ir_taps()
            if pos not in ok:
                names = {"entry": "ENTRY", "cnn": "CAMERA", "voc": "GAS", "clear": "Belt clear"}
                return False, f"not now ({self.state}): only " + " or ".join(names[n] for n in ok) + " works now" if ok                     else f"not now ({self.state}): no fillet tap is expected"
            self.manual_pos = None if pos == "clear" else pos
            return True, {"entry": "fillet placed at ENTRY", "cnn": "fillet is at the CAMERA",
                          "voc": "fillet is at the GAS station", "clear": "belt is clear"}[pos]
        if name == "stop":
            self.running = False
            return True, "line will stop after the current cycle"
        if name == "ack":
            if not self.faults.active:
                return False, "no active faults"
            self.faults.acknowledge()
            return True, "faults acknowledged"
        if name == "reset":
            if self.state not in ("FAULT", "EMERGENCY_STOP"):
                return False, "nothing to reset"
            if self.estop:
                return False, "E-STOP is still pressed / status input reads STOPPED"
            blocked = [n.upper() + "_IR" for n in ("cnn", "voc", "exit") if self._active(n)]
            if blocked:
                return False, f"belt not clear: {', '.join(blocked)} blocked — remove the fillet"
            if self.cfg_problems:
                return False, "settings file has errors — fix it and restart the program"
            estop_only = bool(self.faults.active) and all(a["code"] == "ESTOP-001" for a in self.faults.active)
            if estop_only:
                # one tap on Reset is the acknowledgement; E-STOP presses do not use up the faults-per-hour limit
                self.faults.acknowledge()
            refusal = None if estop_only else self.faults.reset_refusal()
            if refusal:
                return False, refusal
            self.faults.reset(count=not estop_only)
            self.warned.clear()
            self._enter("SELF_TEST")
            return True, "reset — running self-test (chute will return home to FRESH)"
        if name == "tool":
            return self._start_tool(kw.get("tool"), kw.get("arg"))
        if name == "system":
            if self.cycle is not None:
                return False, "a fillet is being inspected — wait for the cycle to finish"
            if self.tool_gen is not None:
                return False, f"test '{self.tool['label']}' is still running"
            if self.mode != "hardware":
                return False, "not available in simulation"
            self.running = False
            self._send_safe_stop()
            if self.motor.alive():
                self._cmd(self.motor, "LIGHT", "OFF", component="inspection light", msg="LIGHT OFF (system action)")
            if self.sensor.alive():
                self._cmd(self.sensor, "FAN", "OFF", component="VOC fan", msg="FAN OFF (system action)")
            return True, "outputs made safe"
        if name == "apply_config":
            self.pending_cfg = kw["cfg"]
            return True, "saved — applied when the line is idle"
        return False, f"unknown command {name!r}"

    # ================================================================ states
    def _s_boot(self, now):
        if self.cfg_problems:
            for key, reason in self.cfg_problems:
                self._fault("CFG-001", key=key, reason=reason)
            return
        self._enter("SELF_TEST")

    def _s_self_test(self, now):
        d = self.data
        if self.phase is None:
            self.warmup_left_min = None
            for link in (self.motor, self.sensor):
                link.hb_enabled = False
                d[f"hello_{link.name}"] = link.request_hello()
            if self.vision.status()[0] != "ready":
                self.vision.start()
            d.update(t0=now, nodes_ok=False)
            self._set_phase("handshake")
            return
        if self.phase == "handshake":
            for link in (self.motor, self.sensor):
                if link.hello is None:
                    if now - d["t0"] > C.get(self.cfg, "link.hello_timeout_s"):
                        self._fault("COM-001", node=link.name, port=C.get(self.cfg, f"nodes.{link.name}.port"),
                                    timeout=C.get(self.cfg, "link.hello_timeout_s"))
                        return
                    if link.result(d[f"hello_{link.name}"]) == "timeout":
                        d[f"hello_{link.name}"] = link.request_hello()
                    return
            for link in (self.motor, self.sensor):
                h = link.hello
                if h.get("proto") != "2":
                    self._fault("COM-001", node=link.name, port=f"protocol {h.get('proto')} (need 2)", timeout=0)
                    return
                if h.get("cfg") != C.firmware_hash(self.cfg, link.name):
                    self._fault("CFG-002", node=link.name, expected=C.firmware_hash(self.cfg, link.name),
                                actual=h.get("cfg"))
                    return
                link.hb_enabled = True
                self._ev("DATA_RECEIVED", f"{link.name} node", f"HELLO fw={h.get('fw')} ver={h.get('ver')} cfg ok")
            d["safe"] = [self._cmd(self.motor, "BELT", "STOP"), self._cmd(self.motor, "LIGHT", "OFF"),
                         self._cmd(self.sensor, "FAN", "OFF")]
            self._set_phase("checks")
            return
        if self.phase == "checks":
            if self.tool_gen is not None:   # a test owns the outputs during warm-up: re-home the chute once warm-up ends
                d["rehome"] = True
                return
            acks = [self._wait(self.motor, d["safe"][0], "MOT-003", cmd="BELT STOP"),
                    self._wait(self.motor, d["safe"][1], "REL-002", cmd="OFF"),
                    self._wait(self.sensor, d["safe"][2], "FAN-002", cmd="OFF")]
            if self.state != "SELF_TEST" or None in acks:
                return
            if not (self.motor.status and self.sensor.status):
                return
            vs, detail, code = self.vision.status()
            if vs == "failed":
                self._fault(code or "CNN-002", backend=C.get(self.cfg, "camera.backend"), detail=detail)
                return
            if vs != "ready":
                if now - d["t0"] > C.get(self.cfg, "model.startup_timeout_s"):
                    self._fault("CNN-002", detail=f"worker not ready after {C.get(self.cfg, 'model.startup_timeout_s')}s")
                return
            if C.get(self.cfg, "camera.backend") != C.get(self.cfg, "model.trained_on_camera"):
                self._warn("CNN-005", once_key="CNN-005", backend=C.get(self.cfg, "camera.backend"),
                           trained=C.get(self.cfg, "model.trained_on_camera"))
            for n in ("cnn", "voc", "exit"):
                if self._active(n):
                    self._fault("TRK-001", sensor=n.upper() + "_IR", state="SELF_TEST (belt must be empty)")
                    return
            if not d.get("rehome") and "home_seq" not in d:   # always re-home: no sensor proves where the chute is, and status may be stale
                d["home_seq"] = self._chute_cmd(HOME, component="chute", msg="home chute")
                if d["home_seq"] is False:
                    return
                d["home_t"] = now
            if not d.get("rehome") and not any(pos == HOME for pos, _ in d.get("chute_evt", [])):
                if now - d["home_t"] > C.get(self.cfg, "chute.travel_ms") / 1000 + 1:
                    self._fault("ACT-001", target=HOME, timeout=C.get(self.cfg, "chute.travel_ms"))
                return
            if not d.get("rehome"):         # after a test the chute stays where the test left it until warm-up ends
                self.chute_expected = HOME
            if self.pending_cfg is not None:   # settings saved during warm-up (e.g. warm-up off) apply now
                self._apply_pending_cfg()
            if C.get(self.cfg, "fusion.voc_mode") != "disabled" and C.get(self.cfg, "voc.warmup") == "on":
                up_min = float(self.sensor.status.get("up", 0)) / 60
                need = C.get(self.cfg, "voc.warmup_min")
                self.warmup_left_min = max(0.0, need - up_min)
                if up_min < need:
                    self._warn("VOC-005", once_key="VOC-005", done=f"{up_min:.0f}", need=need)
                    return
            self.warmup_left_min = 0.0
            if d.pop("rehome", False):      # a test moved the chute during warm-up: home it before the line is ready
                d.pop("home_seq", None)
                d.pop("chute_evt", None)
                return
            self._read_env(warn=True)
            self._ev("VERIFIED", "machine", "self-test passed")
            self._enter("IDLE_READY")

    def _apply_pending_cfg(self):
        self.cfg, self.pending_cfg = self.pending_cfg, None
        self.cfg_hash = C.config_hash(self.cfg)
        if not self._manual_ir():
            self.manual_pos = None      # switched to automatic: a stale tap must not look like a fillet
        self._ev("INFO", "configuration", f"operator settings applied (hash {self.cfg_hash})")

    def _s_idle_ready(self, now):
        if self.pending_cfg is not None:
            self._apply_pending_cfg()
        if self.tool_gen is not None:   # a dashboard test owns the outputs: no new cycle, no belt checks
            return
        for n in ("cnn", "voc", "exit"):
            if self._active(n):
                self._fault("TRK-001", sensor=n.upper() + "_IR", state="IDLE_READY (belt should be empty)")
                return
        if not self.armed:
            if self._active("entry"):
                self.clear_since = None
            elif self.clear_since is None:
                self.clear_since = now
            elif now - self.clear_since >= C.get(self.cfg, "conveyor.rearm_clear_s"):
                self.armed = True
                self._ev("INFO", "ENTRY_IR", "entry clear — ready for next fillet")
            return
        if self.running and self._active("entry"):
            self._new_cycle(now)
            self._enter("FILLET_DETECTED")

    def _new_cycle(self, now):
        cid = self.store.next_id(self.clock.wall() if hasattr(self.clock, "wall") else now)
        self.cycle = {"id": cid, "t0": now, "started": self.clock.wall() if hasattr(self.clock, "wall") else now,
                      "status": "INCOMPLETE", "outcome": None, "reasons": [], "stages": {}, "faults": [],
                      "cnn": None, "anomaly": None, "voc": None, "env": None, "chute_target": None,
                      "chute_feedback": None, "discharge": None, "config_hash": self.cfg_hash, "mode": self.mode,
                      "camera_backend": C.get(self.cfg, "camera.backend"), "model": C.get(self.cfg, "model.path"),
                      "ir_source": "manual" if self._manual_ir() else "sensors"}
        self.store.save(self.cycle)
        self.warned = {w for w in self.warned if not w.startswith("cycle:")}
        self._ev("REQUESTED", "ENTRY_IR", f"fillet detected — cycle {cid}")

    def _s_fillet_detected(self, now):
        # a flicker on ENTRY is not a removed fillet: cancel only after ENTRY_DROPOUT_S of continuous clear
        if self._active("entry"):
            self.data.pop("entry_clear_t", None)
        elif now - self.data.setdefault("entry_clear_t", now) >= ENTRY_DROPOUT_S:
            self._ev("INFO", "ENTRY_IR", "fillet removed during safety hold — cycle cancelled")
            self._close_cycle("CANCELLED")
            self._enter("IDLE_READY")
            return
        if now - self.t_state >= C.get(self.cfg, "conveyor.entry_hold_s"):
            self._enter("MOVE_TO_CAMERA")

    def _move(self, now, target, centering_key, next_state, allowed, need_entry_clear):
        d = self.data
        if self.phase is None:
            if need_entry_clear and self._active("entry"):
                self._warn("TRK-002", once_key=f"cycle:TRK-002:{self.state}")
                return
            if self.chute_expected is None or self.chute_move is not None:
                self._fault("ACT-003", detail="belt start blocked: no finished chute command")
                return
            d["seq"] = self._cmd(self.motor, "BELT", "FWD", C.get(self.cfg, "conveyor.speed_hz"), component="belt", msg=f"BELT FWD -> {target.upper()}_IR")
            self._set_phase("start")
            return
        if self._unexpected_edges(allowed | {target}):
            return
        if self._rose(target) and "reached" not in d:
            d["reached"] = now
        if self.phase == "start":
            r = self._wait(self.motor, d["seq"], "MOT-003", cmd="BELT FWD")
            if r:
                self._set_phase("seek")
            return
        if self.phase == "seek":
            if "reached" in d:
                if self._manual_ir():   # no sensor saw it: the operator's tap is not position feedback
                    self._ev("UNVERIFIED", f"{target.upper()}_IR", f"operator reported fillet at {target.upper()}_IR",
                             duration=round(now - self.t_state, 2))
                else:
                    self._ev("POSITION_FEEDBACK_OK", f"{target.upper()}_IR", f"fillet reached {target.upper()}_IR",
                             duration=round(now - self.t_state, 2))
                self._set_phase("center")
                self.t_phase = d["reached"]
            elif now - self.t_phase > C.get(self.cfg, "conveyor.checkpoint_timeout_s"):
                self._send_safe_stop()
                self._fault("MOT-001", sensor=f"{target.upper()}_IR",
                            timeout=C.get(self.cfg, "conveyor.checkpoint_timeout_s"))
            return
        if self.phase == "center":
            if now - self.t_phase >= C.get(self.cfg, centering_key):
                d["seq"] = self._cmd(self.motor, "BELT", "STOP", component="belt", msg="BELT STOP (centred)")
                self._set_phase("stop")
            return
        if self.phase == "stop":
            if self._wait(self.motor, d["seq"], "MOT-003", cmd="BELT STOP"):
                on_station = self._active(target)
                if target == "voc":
                    # VOC_IR sits at the chamber entrance: the centering run carries the fillet past it into the
                    # chamber, so a clear VOC_IR here is normal. The operator sets the time by eye.
                    self._ev("UNVERIFIED", "VOC_IR", f"fillet carried {C.get(self.cfg, centering_key)} s into the chamber "
                             f"(VOC_IR {'still blocked' if on_station else 'clear'}; no sensor inside the chamber)")
                else:
                    self.cycle.setdefault("on_station", {})[target] = on_station
                    if not on_station:
                        self._warn("TRK-003", sensor=f"{target.upper()}_IR", key=centering_key)
                self._enter(next_state)

    def _s_move_to_camera(self, now):
        self._move(now, "cnn", "conveyor.camera_centering_s", "CAMERA_LIGHT_ON", set(), need_entry_clear=False)

    def _s_camera_light_on(self, now):
        if self.phase is None:
            self.data["seq"] = self._cmd(self.motor, "LIGHT", "ON", component="inspection light")
            self._set_phase("ack")
        elif self._wait(self.motor, self.data["seq"], "REL-002", cmd="ON"):
            self._ev("COMMAND_SENT", "inspection light", "light ON acknowledged (no current sense: lamp not verified)")
            self._enter("CAMERA_SETTLE")

    def _s_camera_settle(self, now):
        if now - self.t_state >= C.get(self.cfg, "relays.light.settle_s"):
            self._enter("CAPTURE_IMAGE")

    def _vision_msgs(self, kind):
        """Current-cycle messages of `kind`; other current-cycle messages stay buffered for the next state."""
        for m in self.vision.poll():
            if m.get("cycle") == self._cid() and m["type"] in ("captured", "result"):
                self.vbuf.append(m)
            elif m["type"] == "crashed":
                self._fault("CNN-002", detail=m.get("detail", "worker exited"))
            else:
                self._warn("COM-004", detail=f"vision: {m['type']} for {m.get('cycle')} discarded (not current cycle)")
        self.vbuf = [m for m in self.vbuf if m.get("cycle") == self._cid()]
        out = [m for m in self.vbuf if m["type"] == kind]
        self.vbuf = [m for m in self.vbuf if m["type"] != kind]
        return out

    def _s_capture_image(self, now):
        d = self.data
        if self.phase is None:
            d["tries"] = d.get("tries", 0) + 1
            self.vision.request(self._cid())
            self._ev("REQUESTED", "camera", f"capture try {d['tries']}")
            self._set_phase("wait")
            return
        retries = C.get(self.cfg, "camera.capture_retries")
        for m in self._vision_msgs("captured"):
            if m["ok"]:
                self.cycle["cnn"] = {"image": m.get("path"), "image_stats": m.get("stats")}
                self._ev("DATA_RECEIVED", "camera", f"image captured {m.get('path')}", actual=m.get("stats"))
                self._enter("CNN_INFERENCE")
                return
            else:
                self._warn(m.get("code", "CAM-002"), backend=C.get(self.cfg, "camera.backend"),
                           detail=m.get("detail"), tries=d["tries"])
                if self.state != "CAPTURE_IMAGE":
                    return
                if d["tries"] <= retries:
                    self._set_phase(None)
                else:
                    self._cnn_failed(f"capture failed: {m.get('detail')}")
                return
        if now - self.t_phase > C.get(self.cfg, "camera.capture_timeout_s"):
            self._warn("CAM-002", backend=C.get(self.cfg, "camera.backend"), detail="timeout", tries=d["tries"])
            if self.state != "CAPTURE_IMAGE":
                return
            if d["tries"] <= retries:
                self._set_phase(None)
            else:
                self._cnn_failed("capture timed out")

    def _cnn_failed(self, why):
        self.cycle["cnn"] = {**(self.cycle.get("cnn") or {}), "valid": False, "error": why}
        self.cycle["anomaly"] = {"verdict": "not_run"}
        self._enter("CAMERA_RESULT_VALIDATION")

    def _s_cnn_inference(self, now):
        for m in self._vision_msgs("result"):
            if not m.get("ok"):
                self._warn("CNN-004", detail=f"inference error: {m.get('detail')}")
                if self.state == "CNN_INFERENCE":
                    self._cnn_failed(m.get("detail"))
                return
            self.cycle["cnn"].update({k: m.get(k) for k in ("label", "index", "confidence", "probs", "duration_s")})
            self.cycle["anomaly"] = m.get("anomaly") or {"verdict": "not_run"}
            self._ev("DATA_RECEIVED", "CNN", f"{m.get('label')} {m.get('confidence', 0):.3f} "
                                             f"in {m.get('duration_s', 0):.2f}s; defect scan {self.cycle['anomaly'].get('verdict')}")
            self._enter("CAMERA_RESULT_VALIDATION")
            return
        if now - self.t_state > C.get(self.cfg, "model.inference_timeout_s"):
            self._warn("CNN-003", timeout=C.get(self.cfg, "model.inference_timeout_s"))
            if self.state == "CNN_INFERENCE":
                self._cnn_failed("inference timeout")

    def _s_camera_result_validation(self, now):
        d = self.data
        if self.phase is None:
            d["seq"] = self._cmd(self.motor, "LIGHT", "OFF", component="inspection light")
            cnn = self.cycle["cnn"]
            if cnn.get("valid") is not False:
                labels = C.get(self.cfg, "model.labels")
                tau = C.get(self.cfg, "model.confidence_threshold")
                ok_label = cnn.get("label") in labels
                cnn["valid"] = ok_label
                cnn["confident"] = ok_label and cnn.get("confidence", 0) >= tau
                if not ok_label:
                    self._warn("CNN-004", detail=f"label {cnn.get('label')!r} not in model.labels")
                elif not cnn["confident"]:
                    self._warn("CNN-004", detail=f"low confidence {cnn['confidence']:.2f} < {tau}")
            cnn["domain_ok"] = C.get(self.cfg, "camera.backend") == C.get(self.cfg, "model.trained_on_camera")
            if self.cycle.get("on_station", {}).get("cnn") is False:
                cnn["valid"] = cnn["confident"] = False
                cnn["error"] = "fillet was not on CNN_IR at capture (centering overshoot/undershoot)"
            self._ev("VERIFIED" if cnn.get("confident") else "UNVERIFIED", "CNN", "camera result validated")
            self._set_phase("light_off")
            return
        if self._wait(self.motor, d["seq"], "REL-002", cmd="OFF"):
            self._enter("MOVE_TO_VOC")

    def _s_move_to_voc(self, now):
        self._move(now, "voc", "conveyor.voc_centering_s", "VOC_PRE_PURGE", set(), need_entry_clear=True)

    def _s_voc_pre_purge(self, now):
        if self.phase is None:
            self.fan_off_at = None
            self.data["seq"] = self._cmd(self.sensor, "FAN", "ON", component="VOC fan", msg="FAN ON (pre-purge)")
            self._set_phase("ack")
        elif self.phase == "ack":
            if self._wait(self.sensor, self.data["seq"], "FAN-002", cmd="ON"):
                self._set_phase("purge")
        elif now - self.t_phase >= C.get(self.cfg, "voc.pre_purge_s"):
            self._enter("VOC_SENSOR_STABILIZE")

    def _s_voc_sensor_stabilize(self, now):
        if self.phase is None:
            self.data["seq"] = self._cmd(self.sensor, "FAN", "OFF", component="VOC fan", msg="FAN OFF (stabilise)")
            self._set_phase("ack")
        elif self.phase == "ack":
            if self._wait(self.sensor, self.data["seq"], "FAN-002", cmd="OFF"):
                self._set_phase("wait")
        elif now - self.t_phase >= C.get(self.cfg, "voc.stabilize_s"):
            self._enter("VOC_SAMPLE")

    def _s_voc_sample(self, now):
        d = self.data
        n = C.get(self.cfg, "voc.sample_count")
        if self.phase is None:
            self.sample_token += 1
            self.samples = []
            d["seq"] = self._cmd(self.sensor, "SAMPLE", n, C.get(self.cfg, "voc.sample_interval_ms"), self.sample_token,
                                 component="VOC sensors")
            self._set_phase("ack")
            return
        if self.phase == "ack":
            if self._wait(self.sensor, d["seq"], "VOC-003"):
                self._set_phase("collect")
            return
        if d.get("sample_done") or len(self.samples) >= n:
            self._ev("DATA_RECEIVED", "VOC sensors", f"{len(self.samples)}/{n} samples")
            self._enter("VOC_POST_PURGE")
        elif now - self.t_phase > C.get(self.cfg, "voc.sample_timeout_s"):
            self._warn("VOC-003", got=len(self.samples), want=n)
            if self.state == "VOC_SAMPLE":
                self._enter("VOC_POST_PURGE")

    def _s_voc_post_purge(self, now):
        if self.phase is None:
            self.data["seq"] = self._cmd(self.sensor, "FAN", "ON", component="VOC fan", msg="FAN ON (post-purge)")
            self._set_phase("ack")
        elif self._wait(self.sensor, self.data["seq"], "FAN-002", cmd="ON"):
            self.fan_off_at = now + C.get(self.cfg, "voc.post_purge_s")
            self._enter("VOC_RESULT_VALIDATION")

    def _read_env(self, warn=False):
        t, h, err = self.env.read()
        now = self.now()
        lo_t, hi_t = C.get(self.cfg, "environment.valid_temp_c")
        lo_h, hi_h = C.get(self.cfg, "environment.valid_rh")
        if err is None and not (lo_t <= t <= hi_t and lo_h <= h <= hi_h):
            err = f"out of range: {t} °C, {h} %RH"
        if err is None:
            self.env_last = {"temperature_c": t, "humidity_pct": h, "t": now, "valid": True}
        else:
            stale = now - self.env_last.get("t", -1e9) > C.get(self.cfg, "environment.stale_s")
            if stale:
                self.env_last = {"temperature_c": None, "humidity_pct": None, "t": now, "valid": False, "error": err}
            self._warn("ENV-001", once_key=f"cycle:ENV:{err}" if not warn else f"ENV:{err}", detail=err)
        return self.env_last

    def _s_voc_result_validation(self, now):
        res, faults = voc.evaluate(self.cfg, self.samples)
        for code, ctx in faults:
            self._warn(code, **ctx)
        if self.state != "VOC_RESULT_VALIDATION":
            return
        self.cycle["voc"] = res
        self.cycle["env"] = dict(self._read_env())
        self._ev("VERIFIED" if res["valid"] else "UNVERIFIED", "VOC station",
                 f"{res['n_valid']} valid sensors, verdict {res['verdict'] or 'none'}")
        self._enter("DECISION_FUSION")

    def _s_decision_fusion(self, now):
        c = self.cycle
        outcome, reasons = fusion.decide(self.cfg["fusion"], c["cnn"] or {"valid": False}, c["anomaly"],
                                         c["voc"] or {"valid": False})
        c["outcome"] = c["decision"] = outcome
        c["reasons"] = reasons
        c["chute_target"] = outcome
        self._ev("INFO", "fusion", f"decision {outcome}: " + "; ".join(reasons))
        self._enter("MOVE_TO_SORT_POSITION")

    def _chute_to(self, now, target, next_state):
        d = self.data
        if self.phase is None:
            if self.motor.status.get("belt") != "STOP":     # status lags the STOP ACK by up to one HB
                if now - self.t_state > 1.0:
                    self._fault("ACT-003", detail="chute move blocked: belt not reported stopped")
                return
            if self.chute_status == target and self.chute_expected == target:
                self._ev("UNVERIFIED", "chute", f"already commanded to {target} (no position sensor)")
                self._set_phase("settle")
                return
            self.chute_expected = None
            if self._chute_cmd(target):
                self._set_phase("move")
            return
        if self.phase == "move":
            for pos, ms in d.pop("chute_evt", []):
                if pos != target:
                    self._fault("ACT-001", target=target, timeout=C.get(self.cfg, "chute.travel_ms"))
                    return
                self._ev("UNVERIFIED", "chute", f"{target} commanded, {ms} ms travel time passed (no position sensor)")
                self._set_phase("settle")
                return
            if now - self.t_phase > C.get(self.cfg, "chute.travel_ms") / 1000 + 1.0:
                self._fault("ACT-001", target=target, timeout=C.get(self.cfg, "chute.travel_ms"))
            return
        if self.phase == "settle" and now - self.t_phase >= C.get(self.cfg, "chute.settle_ms") / 1000:
            self.chute_expected = target
            self._enter(next_state)

    def _s_move_to_sort_position(self, now):
        self._chute_to(now, self.cycle["chute_target"], "SORT_DISCHARGE")
        if self.state == "SORT_DISCHARGE":
            self.cycle["chute_feedback"] = "COMMAND_SENT_UNVERIFIED"

    def _s_sort_discharge(self, now):
        d = self.data
        if self.phase is None:
            if self._active("entry"):
                self._warn("TRK-002", once_key="cycle:TRK-002:discharge")
                return
            d["seq"] = self._cmd(self.motor, "BELT", "FWD", C.get(self.cfg, "conveyor.speed_hz"), component="belt", msg="BELT FWD (discharge)")
            d["exit_seen"] = False
            if self._manual_ir():
                self.manual_pos = None  # the discharge run carries the fillet off the belt
            self._set_phase("start")
            return
        if self._unexpected_edges({"exit"}):
            return
        if self._rose("exit"):
            d["exit_seen"] = True
        if self.phase == "start":
            if self._wait(self.motor, d["seq"], "MOT-003", cmd="BELT FWD"):
                self._set_phase("run")
        elif self.phase == "run" and now - self.t_phase >= C.get(self.cfg, "conveyor.discharge_s"):
            d["seq"] = self._cmd(self.motor, "BELT", "STOP", component="belt", msg="BELT STOP (discharge done)")
            self._set_phase("stop")
        elif self.phase == "stop" and self._wait(self.motor, d["seq"], "MOT-003", cmd="BELT STOP"):
            self._enter("VERIFY_SORT")
            self.data["exit_seen"] = d["exit_seen"]

    def _s_verify_sort(self, now):
        if self._active("voc"):
            self._fault("MOT-002", detail="fillet still on VOC_IR after the discharge run")
            return
        fitted = C.get(self.cfg, "pins.pi.exit_ir") >= 0
        if fitted and not self.data.get("exit_seen"):
            self._fault("MOT-002", detail="EXIT_IR did not see the fillet leave the belt")
            return
        self.cycle["discharge"] = "VERIFIED" if fitted else "UNVERIFIED"
        self._ev("VERIFIED" if fitted else "UNVERIFIED", "discharge",
                 "fillet left the belt into the chute" + ("" if fitted else " (no exit sensor: not verified)"))
        self._enter("RETURN_TO_HOME")

    def _s_return_to_home(self, now):
        self._chute_to(now, HOME, "CYCLE_COMPLETE")

    def _s_cycle_complete(self, now):
        self.counts[self.cycle["outcome"]] += 1
        self._close_cycle("COMPLETE")
        self.armed, self.clear_since = False, None
        self._enter("IDLE_READY")

    def _close_cycle(self, status):
        c = self.cycle
        if c is None:
            return
        for s in c["stages"].values():
            if s["status"] == "active":
                s.update(status="done" if status == "COMPLETE" else "failed", end=self.now())
        c["status"] = status
        c["ended"] = self.clock.wall() if hasattr(self.clock, "wall") else self.now()
        c["duration_s"] = round(self.now() - c["t0"], 2)
        self.store.save(c)
        self._ev("INFO", "machine", f"cycle {c['id']} closed: {status} {c.get('outcome') or ''}".strip())
        self.last_cycle, self.cycle = c, None

    def _safe_outputs(self):
        """Tracked and re-sent until ACKed (_resend_safe): a lost STOP must not leave the belt running.
        E-STOP stops only the moving parts (belt; the chute servo holds); light and fan keep their own auto-off timers."""
        outputs = [(self.motor, "BELT", "STOP", "belt")]
        if self.state != "EMERGENCY_STOP":
            self.fan_off_at = None
            outputs += [(self.motor, "LIGHT", "OFF", "inspection light"),
                        (self.sensor, "FAN", C.get(self.cfg, "relays.fan.fault_state").upper(), "VOC fan")]
        self.safe_cmds = []
        for link, typ, arg, comp in outputs:
            seq = self._cmd(link, typ, arg, component=comp, msg=f"{typ} {arg} (safe state)") if link.alive() else None
            self.safe_cmds.append([link, typ, arg, comp, seq, self.now()])
        # chute: hold where it is (no command) — homing waits for operator reset

    def _resend_safe(self):
        for item in self.safe_cmds:
            link, typ, arg, comp, seq, t = item
            r = link.result(seq) if seq else None
            if r == "ack":
                continue
            # never sent, NAKed or timed out: send again (at most every 2 s, so a dead link cannot flood the log)
            if (seq is None or r is not None) and link.alive() and self.now() - t >= 2.0:
                item[4] = self._cmd(link, typ, arg, component=comp, msg=f"{typ} {arg} (safe state, re-sent)")
                item[5] = self.now()

    def _s_fault(self, now):
        if self.phase is None:
            self._safe_outputs()
            if self.cycle and self.state == "EMERGENCY_STOP":
                # interrupted by the operator: kept in History as ABORTED, but not counted in any bin or as failed
                if self.cycle.get("discharge") is None:
                    self.cycle["outcome"] = "ABORTED"
                self._close_cycle("ABORTED")
            elif self.cycle:
                if self.cycle.get("discharge") is None:      # never reached its bin: the decision was not acted on
                    self.cycle["outcome"] = "INSPECTION_FAILED"
                self.counts["FAILED"] += 1
                self._close_cycle("FAILED")
            self._set_phase("latched")
        else:
            self._diag_links()
            self._resend_safe()

    def _diag_links(self):
        """Faulted before the handshake (e.g. E-STOP at power-on): still connect the boards so the Test page
        can diagnose them. HELLO puts a node in its safe state, so this never moves anything."""
        for link in (self.motor, self.sensor):
            if link.hello is not None:
                link.hb_enabled = True
                continue
            seq, t = self.data.get("diag_" + link.name, (None, 0.0))
            if seq is None or (link.result(seq) is not None and self.now() - t >= 3.0):
                self.data["diag_" + link.name] = (link.request_hello(), self.now())

    _s_emergency_stop = _s_fault

    # ================================================================ dashboard tests (Tools tab)
    TOOLS = {"all": ("Check everything (no motion)", False), "gas": ("Gas sensors", False),
             "env": ("Temperature / humidity", False), "camera": ("Camera + CNN", False),
             "light": ("Inspection light", False), "fan": ("VOC fan", False),
             "chute": ("Chute servo", True), "belt": ("Belt jog", True)}

    def tool_permission(self):
        """(tests_ok, motion_ok, reason): the dashboard greys buttons out with this; _start_tool re-checks."""
        if self.tool_gen is not None:
            return False, False, f"test '{self.tool['label']}' is running"
        if self.cycle is not None or self.state in IN_CYCLE:
            return False, False, "a fillet is being inspected"
        if self.state not in ("IDLE_READY", "SELF_TEST", "FAULT", "EMERGENCY_STOP"):
            return False, False, f"machine is starting ({self.state})"
        if self.estop:
            return True, False, "E-STOP is pressed / not wired"
        if self.state == "SELF_TEST" and (self.warmup_left_min or 0) > 0:
            return True, True, ""           # every check passed and the chute is homed; only gas warm-up is left
        if self.state != "IDLE_READY":
            return True, False, f"motion tests need the line ready (now {self.state})"
        return True, True, ""

    def _start_tool(self, name, arg):
        if name not in self.TOOLS:
            return False, f"unknown test {name!r}"
        label, motion = self.TOOLS[name]
        tests_ok, motion_ok, why = self.tool_permission()
        if not tests_ok or (motion and not motion_ok):
            return False, why
        arg = None if arg is None else str(arg).upper()
        if name in ("light", "fan") and arg not in ("ON", "OFF"):
            return False, "use ON or OFF"
        if name == "chute" and arg not in ("FRESH", "REVIEW", "SPOILED"):
            return False, "use FRESH, REVIEW or SPOILED"
        if name == "belt":
            try:
                secs = float(arg)
            except (TypeError, ValueError):
                return False, "belt time must be a number of seconds"
            if not 0.5 <= secs <= 5:
                return False, "belt jog must be 0.5 to 5 s"
            if self.chute_expected is None or self.chute_move is not None:
                return False, "move the chute once first (the belt only runs after a finished chute move)"
        link = self.sensor if name in ("gas", "fan") else self.motor
        if name in ("gas", "fan", "light", "chute", "belt") and not link.alive():
            return False, f"{link.name} node is offline — check its USB cable"
        gen = {"all": self._tool_all, "gas": self._tool_gas, "env": self._tool_env, "camera": self._tool_camera,
               "light": lambda: self._tool_relay(self.motor, "LIGHT", "light", "Inspection light", arg),
               "fan": lambda: self._tool_relay(self.sensor, "FAN", "fan", "VOC fan", arg),
               "chute": lambda: self._tool_chute(arg), "belt": lambda: self._tool_belt(float(arg))}[name]()
        self.tool = {"name": name, "label": label + (f" {arg}" if arg else ""), "motion": motion, "status": "running",
                     "lines": [], "t0": self.now(), "t1": None, "image": None}
        self.tool_gen = gen
        self._ev("REQUESTED", "dashboard test", f"test started: {self.tool['label']}")
        return True, f"started: {self.tool['label']}"

    def _run_tool(self):
        if self.tool_gen is None:
            return
        t = self.tool
        if t["motion"] and (self.state not in ("IDLE_READY", "SELF_TEST") or self.estop):   # SELF_TEST: only via warm-up permission
            self.tool_gen.close()
            self._send_safe_stop()
            self._t_line(t["label"], "FAIL", f"stopped: machine went to {self.state}")
            return self._finish_tool()
        try:
            next(self.tool_gen)
        except StopIteration:
            self._finish_tool()
        except Exception as e:          # a broken test must never take the machine loop down
            self._t_line(t["label"], "FAIL", f"{type(e).__name__}: {e}")
            self._finish_tool()

    def _finish_tool(self):
        t = self.tool
        self.tool_gen, self.tool_token = None, None
        t["t1"] = self.now()
        st = [x["status"] for x in t["lines"]]
        t["status"] = "failed" if "FAIL" in st else "check" if "CHECK" in st else "done"
        self._ev("INFO", "dashboard test", f"test finished: {t['label']} -> {t['status'].upper()}")

    def _t_line(self, part, status, detail=""):
        self.tool["lines"].append({"part": part, "status": status, "detail": detail})

    def _t_sleep(self, secs):
        end = self.now() + secs
        while self.now() < end:
            yield

    def _t_send(self, link, typ, *args):
        seq = self._cmd(link, typ, *args, component="dashboard test")
        while (r := link.result(seq)) is None:
            yield
        return r

    def _tool_all(self):
        yield from self._tool_env()
        yield from self._tool_gas()
        yield from self._tool_camera()
        for link, typ, key, part in ((self.motor, "LIGHT", "light", "Inspection light"),
                                     (self.sensor, "FAN", "fan", "VOC fan")):
            if not link.alive():
                self._t_line(part, "FAIL", f"{link.name} node offline — check its USB cable")
                continue
            yield from self._tool_relay(link, typ, key, part, "ON")
            yield from self._t_sleep(1.5)
            yield from self._tool_relay(link, typ, key, part, "OFF")

    def _tool_env(self):
        t, rh, err = self.env.read()
        self._t_line("Temperature / humidity", "FAIL" if err else "OK", err or f"{t} °C, {rh} %RH")
        yield

    def _tool_gas(self):
        part = "Gas sensors"
        if not self.sensor.alive():
            self._t_line(part, "FAIL", "sensor node offline — check its USB cable")
            return
        self.tool_n += 1
        tok, n, interval = f"tool{self.tool_n}", 20, 250
        self.tool_token, self.tool_samples, self.tool_done = tok, [], False
        r = yield from self._t_send(self.sensor, "SAMPLE", n, interval, tok)
        if r != "ack":
            self._t_line(part, "FAIL", f"sensor node did not start sampling ({r})")
            return
        end = self.now() + n * interval / 1000 + 3
        while not self.tool_done and self.now() < end:
            yield
        self.tool_token = None
        if not self.tool_samples:
            self._t_line(part, "FAIL", "no readings came back from the sensor node")
            return
        res, _ = voc.evaluate(self.cfg, self.tool_samples)
        for name, d in res["sensors"].items():
            span = (d.get("max_v") or 0) - (d.get("min_v") or 0)
            if not d["valid"]:
                self._t_line(name.upper(), "FAIL", f"{d['reason']} — check its VCC, GND and signal wire")
            elif span > 1.0:            # shortcut: 1 V swing in 5 s is a wiring hint, not a calibrated limit
                self._t_line(name.upper(), "CHECK", f"avg {d['mean_v']} V but jumps {span:.2f} V — signal wire "
                             "loose/floating or heater unpowered")
            else:
                self._t_line(name.upper(), "OK", f"avg {d['mean_v']} V, steady (swing {span:.2f} V), "
                             f"{len(self.tool_samples)} readings")

    def _tool_camera(self):
        part = "Camera"
        if self.vision.status()[0] in ("failed", "stopped"):
            self.vision.start()         # doubles as "retry camera": a re-plugged cable is picked up here
        end = self.now() + C.get(self.cfg, "model.startup_timeout_s")
        while self.vision.status()[0] == "starting" and self.now() < end:
            yield
        vs, detail, code = self.vision.status()
        if vs != "ready":
            self._t_line(part, "FAIL", f"{code or ''} {detail or vs} — check the camera cable".strip())
            return
        self.tool_n += 1
        cid = f"TEST-{self.tool_n}"
        self.vision.request(cid)
        end = self.now() + C.get(self.cfg, "camera.capture_timeout_s") + C.get(self.cfg, "model.inference_timeout_s") + 2
        got_capture = False
        while self.now() < end:
            for m in self.vision.poll():
                if m["type"] == "crashed":
                    self._t_line(part, "FAIL", m.get("detail", "camera worker crashed"))
                    return
                if m.get("cycle") != cid:
                    continue
                if m["type"] == "captured":
                    got_capture = True
                    if not m["ok"]:
                        self._t_line(part, "FAIL", f"{m.get('code', '')} {m.get('detail', '')}".strip())
                        return
                    self.tool["image"] = m.get("path")
                    st = m.get("stats") or {}
                    self._t_line(part, "OK", f"photo taken (brightness {st.get('mean')}, sharpness {st.get('sharpness')})")
                elif m["type"] == "result":
                    if m["ok"]:
                        self._t_line("CNN model", "OK", f"says {m['label']} ({m['confidence']:.2f}) in {m.get('duration_s')} s")
                    else:
                        self._t_line("CNN model", "FAIL", m.get("detail", "inference failed"))
                    return
            yield
        self._t_line("CNN model" if got_capture else part, "FAIL", "timed out waiting for the camera worker")

    def _tool_relay(self, link, typ, key, part, arg):
        r = yield from self._t_send(link, typ, arg)
        if r != "ack":
            self._t_line(f"{part} {arg}", "FAIL", f"{link.name} node refused {typ} {arg} ({r})")
            return
        if typ == "FAN":                # never leave the fan running unattended
            self.fan_off_at = self.now() + 60 if arg == "ON" else None
        yield from self._t_sleep(0.6)   # wait for the node's next status report
        seen = link.status.get(key)
        ok = seen == ("1" if arg == "ON" else "0")
        note = {("FAN", "ON"): " (turns itself off after 60 s)",
                ("LIGHT", "ON"): " (firmware turns it off after 30 s)"}.get((typ, arg), "")
        self._t_line(f"{part} {arg}", "OK" if ok else "FAIL",
                     ("node switched it — listen for the relay click" + note) if ok else f"node reports {key}={seen}")

    def _tool_chute(self, pos):
        self.data.pop("chute_evt", None)
        if self.motor.status.get("belt") != "STOP":
            self._t_line(f"Chute -> {pos}", "FAIL", "belt is not reported stopped")
            return
        if not self._chute_cmd(pos, component="dashboard test"):
            self._t_line(f"Chute -> {pos}", "FAIL", "no servo signal (see fault ACT-002)")
            return
        end = self.now() + C.get(self.cfg, "chute.travel_ms") / 1000 + 1
        while self.now() < end:
            if any(p == pos for p, _ in self.data.get("chute_evt", [])):
                self.chute_expected = pos
                self._t_line(f"Chute -> {pos}", "OK", "command done — watch that it really moved (no position sensor)")
                return
            yield
        self._t_line(f"Chute -> {pos}", "FAIL", "motor node never reported the move finished")

    def _tool_belt(self, secs):
        hz = C.get(self.cfg, "conveyor.speed_hz")
        r = yield from self._t_send(self.motor, "BELT", "FWD", hz)
        if r != "ack":
            self._t_line("Belt", "FAIL", f"motor node refused ({r})")
            return
        try:
            yield from self._t_sleep(secs)
        except GeneratorExit:           # test abandoned half-way: stop now, nobody waits for the ACK
            self._cmd(self.motor, "BELT", "STOP", component="belt", msg="BELT STOP (jog abandoned)")
            raise
        r = yield from self._t_send(self.motor, "BELT", "STOP")
        if r != "ack":
            self._send_safe_stop()
            self._t_line("Belt", "FAIL", f"STOP not confirmed ({r}) — switch the belt power off if it still runs")
            return
        self._t_line("Belt", "OK", f"ran {secs:g} s at {hz} pulses/s and stopped — watch that it really moved")

    # ================================================================ dashboard view
    def snapshot(self):
        with self.lock:
            c = self.cycle or self.last_cycle
            cfg = self.cfg
            return copy.deepcopy({
                "mode": self.mode, "state": self.state, "phase": self.phase, "running": self.running,
                "armed": self.armed, "t": self.now(),
                "cycle": c and {k: v for k, v in c.items() if k != "voc"} | {"voc": c.get("voc") and {
                    k: v for k, v in c["voc"].items() if k != "raw_mv"}},
                "cycle_active": self.cycle is not None,
                "stages": STAGES,
                "voc_progress": {"got": len(self.samples), "want": C.get(cfg, "voc.sample_count")}
                if self.state == "VOC_SAMPLE" else None,
                "nodes": {l.name: {"alive": l.alive(), "hello": l.hello,
                                   "status": {**l.status, "chute": self.chute_status} if l is self.motor else l.status}
                          for l in (self.motor, self.sensor)},
                "vision": dict(zip(("status", "detail", "code"), self.vision.status())),
                "ir": {k: v.stable for k, v in self.ir.items()}, "estop": self.estop,
                "manual_ir": self._manual_ir(), "ir_taps": self._ir_taps(),
                "chute_expected": self.chute_expected,
                "env": self.env_last, "warmup_left_min": self.warmup_left_min,
                "faults_active": self.faults.active, "warnings": list(self.ops)[-10:],
                "fault_history": self.faults.history[-30:],
                "counts": self.counts, "events": list(self.events.ring)[-60:],
                "camera_backend": C.get(cfg, "camera.backend"),
                "camera_domain_ok": C.get(cfg, "camera.backend") == C.get(cfg, "model.trained_on_camera"),
                "voc_mode": C.get(cfg, "fusion.voc_mode"), "config_hash": self.cfg_hash,
                "config_problems": self.cfg_problems,
                "sensors": [n for n, _ in C.enabled_sensors(cfg)],
                "tool": self.tool, "tool_permission": dict(zip(("tests", "motion", "reason"), self.tool_permission())),
                "speed_hz": C.get(cfg, "conveyor.speed_hz"),
                # motor firmware before 2.1 ignores the speed in BELT FWD and runs at its compiled step_hz
                "speed_applies": self.mode != "hardware" or (self.motor.hello or {}).get("ver", "0") >= "2.1",
            })
