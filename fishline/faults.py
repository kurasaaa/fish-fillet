"""Central fault catalogue and fault manager (docs/FAULT_DIAGNOSTICS.md).

Every fault names the component, what was observed, possible causes and what to check.
Without voltage/current sensing, causes are phrased as possibilities, never as facts.
"""
INFO, WARNING, ERROR, CRITICAL = "INFO", "WARNING", "ERROR", "CRITICAL"

# code: (severity, component, observed-template, causes, checks, latched)
CATALOGUE = {
    "CFG-001": (CRITICAL, "Configuration", "{key}: {reason}",
                ["value edited incorrectly", "key missing or misspelled"],
                ["fix the named key in config/machine_config.toml, then reset"], True),
    "CFG-002": (CRITICAL, "{node} firmware", "config hash mismatch: Pi expects {expected}, node reports {actual}",
                ["firmware not reflashed after a config change", "wrong sketch flashed to this board"],
                ["run python tools/gen_firmware_config.py", "reflash the {node} node"], True),
    "COM-001": (CRITICAL, "{node} serial link", "no HELLO within {timeout}s on {port}",
                ["USB cable unplugged", "wrong serial port", "node unpowered", "wrong firmware / protocol version"],
                ["check the USB cable", "ls /dev/serial/by-id and compare with nodes.{node}.port",
                 "check the node's power LED"], True),
    "COM-002": (ERROR, "{node} serial link", "{detail}",
                ["link noise or loose USB", "node hung", "baud rate mismatch"],
                ["check the USB cable", "reset the node", "look for NAK reasons in the event log"], True),
    "COM-003": (ERROR, "{node} controller", "node rebooted during operation (boot id {old} -> {new})",
                ["possible brownout: motor/servo current dip on a shared supply", "loose USB cable", "watchdog reset"],
                ["check node supply wiring", "servo on its own supply with common ground", "remove the fillet by hand"], True),
    "COM-004": (WARNING, "Serial protocol", "{detail}",
                ["retransmission", "late reply from a previous command"], ["none unless it repeats"], False),
    "COM-005": (CRITICAL, "{node} controller", "node reports heartbeat lost; it stopped its outputs itself",
                ["Pi software stalled", "USB link interrupted"], ["check the Pi load and the USB cable"], True),
    "ESTOP-001": (CRITICAL, "Emergency stop", "E-STOP status input reads STOPPED",
                  ["E-STOP button pressed", "open wire on the E-STOP status contact"],
                  ["release the button", "check the status contact wiring to the Pi input"], True),
    "CAM-001": (ERROR, "Camera ({backend})", "camera could not be opened: {detail}",
                ["camera unplugged / ribbon loose", "wrong device in camera.usb_device", "camera held by another process"],
                ["check the cable or CSI ribbon", "python -m fishline.vision.worker --list-cameras",
                 "close other programs using the camera"], True),
    "CAM-002": (WARNING, "Camera ({backend})", "capture failed after {tries} tries: {detail}",
                ["USB bandwidth or frozen device", "camera dropped off the bus"],
                ["replug the camera", "check dmesg for USB errors"], False),
    "CAM-003": (WARNING, "Camera / inspection light", "image rejected: {detail}",
                ["inspection light not on (relay, lamp or its supply)", "lens dirty or out of focus",
                 "fillet outside the field of view"],
                ["check the lamp lights when commanded", "clean the lens", "check fillet placement and light_settle_s"], False),
    "CNN-001": (CRITICAL, "CNN model", "model could not be loaded: {detail}",
                ["wrong model.path", "file missing or corrupt", "TensorFlow/Keras version incompatible",
                 "model input/output does not match model.input_size / model.labels"],
                ["check model.path and file size", "check the TensorFlow version on the Pi"], True),
    "CNN-002": (ERROR, "CNN worker", "vision worker failed: {detail}",
                ["out of memory", "TensorFlow crash", "camera driver crash"],
                ["check free memory (free -h)", "see the worker stderr tail in the event log"], True),
    "CNN-003": (WARNING, "CNN", "inference did not finish within {timeout}s",
                ["CPU throttling (heat)", "Pi overloaded"], ["check vcgencmd measure_temp", "check the Pi fan"], False),
    "CNN-004": (WARNING, "CNN", "{detail}",
                ["ambiguous fillet appearance", "lighting differs from the training images"],
                ["review the saved image"], False),
    "CNN-005": (WARNING, "CNN / camera", "camera '{backend}' differs from the model's training camera '{trained}'",
                ["camera.backend was switched"], ["re-validate the model on this camera before trusting results"], False),
    "VOC-001": (WARNING, "{sensor}", "reading invalid: {detail}",
                ["loose signal wire", "possible loss of heater supply", "wrong ADC channel in config", "damaged sensor"],
                ["check {sensor} VCC/heater, GND and signal wires", "check voc.sensors.{sensor}.adc"], False),
    "VOC-002": (WARNING, "{sensor}", "reading stuck: std-dev {sigma} V over {n} samples",
                ["sensor not warmed up", "signal wire disconnected", "ADC fault"],
                ["compare raw samples in the record", "check {sensor} wiring and warm-up time"], False),
    "VOC-003": (WARNING, "VOC sampling", "incomplete: {got} of {want} samples",
                ["sensor node busy or hung", "serial link problem"], ["check the sensor-node link and event log"], False),
    "VOC-004": (WARNING, "VOC station", "only {valid} valid sensors, {need} required",
                ["see VOC-001/VOC-002 for the named sensors"], ["fix the named sensors"], False),
    "VOC-005": (INFO, "VOC heaters", "warm-up incomplete: {done} of {need} min since sensor-node power-on",
                ["line started too soon after power-on"], ["wait — inspections start when warm-up completes"], False),
    "ENV-001": (WARNING, "BME680 temp/RH sensor", "{detail}",
                ["I2C wiring", "environment.bme680_address does not match the board", "possible loss of sensor power"],
                ["i2cdetect -y 1 should show 76 or 77, matching the config", "check SDA/SCL/3.3 V"], False),
    "FAN-002": (ERROR, "VOC fan relay", "fan command {cmd} not acknowledged",
                ["sensor-node link problem"], ["see COM-002"], True),
    "REL-002": (ERROR, "Inspection light relay", "light command {cmd} not acknowledged",
                ["motor-node link problem"], ["see COM-002"], True),
    "MOT-001": (ERROR, "Conveyor belt", "{sensor} not reached within {timeout}s after belt start",
                ["possible loss of motor supply", "stepper driver fault or stalled motor", "belt slipping or jammed", "IR sensor misaligned or dirty"],
                ["check motor supply and fuse", "check the stepper driver settings and wiring, and lower conveyor.step_hz if the motor stalls", "check belt tension / obstruction",
                 "clean and align the {sensor} sensor"], True),
    "MOT-002": (ERROR, "Conveyor discharge", "{detail}",
                ["fillet jammed at the head pulley", "chute inlet blocked", "possible loss of motor supply"],
                ["clear the head pulley and chute", "check motor supply"], True),
    "MOT-003": (ERROR, "Conveyor belt", "belt command {cmd} refused by node: {reason}",
                ["E-STOP active", "run-time limit reached"],
                ["see the named reason"], True),
    "ACT-001": (CRITICAL, "Chute servo command", "{target} move did not finish within {timeout}ms + 1 s",
                ["program stalled", "travel time setting wrong"],
                ["look at the chute: it has no position sensor", "check chute.travel_ms"], True),
    "ACT-002": (CRITICAL, "Chute servo signal ({pin})", "could not send the {target} position: {detail}",
                ["motor node USB unplugged or not answering (servo on the motor node)",
                 "GPIO already used by another program (servo on a Pi GPIO)", "wrong pins.pi.chute_servo"],
                ["check the motor node USB cable and that it is detected", "stop other programs using that GPIO",
                 "check pins.pi.chute_servo (-1 = motor node)", "restart the fishline program"], True),
    "ACT-003": (CRITICAL, "Chute", "{detail}",
                ["the chute is not homed", "an earlier chute command did not finish",
                 "belt still reported running"],
                ["reset so the chute homes to FRESH", "look at the chute: it has no position sensor"], True),
    "TRK-001": (ERROR, "Fillet tracking", "unexpected {sensor} signal during {state}",
                ["second fillet on the belt", "fillet slid back", "sensor glitch"],
                ["clear the belt", "load one fillet at a time"], True),
    "TRK-002": (WARNING, "Loading", "a fillet is on the ENTRY sensor while the line is busy; belt waits",
                ["next fillet loaded too early"], ["remove it; load after the cycle completes"], False),
    "TRK-003": (WARNING, "Fillet positioning", "fillet not on {sensor} after the centering run",
                ["centering time too long or short for the belt speed", "fillet slipped"],
                ["recalibrate {key} with a real fillet", "check belt speed / conveyor.step_hz"], False),
    "SEQ-001": (ERROR, "Inspection sequence", "cycle exceeded {limit}s in state {state}",
                ["a step is hanging"], ["see the preceding events for the slow step"], True),
    "OPS-001": (INFO, "Dashboard", "command '{cmd}' refused in state {state}: {reason}", [], [], False),
}


def _iso(t):
    from datetime import datetime
    return datetime.fromtimestamp(t).isoformat(timespec="seconds")


class _Safe(dict):
    def __missing__(self, k):
        return "{" + k + "}"


def describe(code, **ctx):
    sev, comp, obs, causes, checks, latched = CATALOGUE[code]
    f = lambda s: s.format_map(_Safe(ctx))
    return {"code": code, "severity": sev, "component": f(comp), "observed": f(obs),
            "causes": [f(c) for c in causes], "checks": [f(c) for c in checks], "latched": latched}


class FaultManager:
    def __init__(self, clock, max_resets_per_hour=5):
        self.clock = clock
        self.active = []          # latched faults
        self.history = []         # everything, newest last (bounded)
        self.counts = {}
        self.max_resets = max_resets_per_hour
        self._resets = []

    def raise_(self, code, cycle_id=None, **ctx):
        d = describe(code, **ctx)
        d.update(t=self.clock.now(), cycle_id=cycle_id, acknowledged=False,
                 time=_iso(self.clock.wall()) if hasattr(self.clock, "wall") else "")
        self.counts[code] = self.counts.get(code, 0) + 1
        d["count"] = self.counts[code]
        self.history = (self.history + [d])[-200:]
        if d["latched"] and not any(a["code"] == code and a["observed"] == d["observed"] for a in self.active):
            self.active.append(d)
        return d

    @property
    def latched(self):
        return bool(self.active)

    def acknowledge(self):
        for a in self.active:
            a["acknowledged"] = True

    def reset_refusal(self):
        """None if reset is allowed, else the reason."""
        if any(not a["acknowledged"] for a in self.active):
            return "acknowledge all faults first"
        now = self.clock.now()
        self._resets = [t for t in self._resets if now - t < 3600]
        if len(self._resets) >= self.max_resets:
            return f"more than {self.max_resets} resets in the last hour — engineering check required"
        return None

    def reset(self, count=True):
        if count:
            self._resets.append(self.clock.now())
        self.active = []
