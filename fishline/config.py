"""Load, merge and validate config/machine_config.toml (the single source of truth).

The dashboard may change only OPERATOR_KEYS; those go to operator_overrides.json and
are validated the same way. Firmware values are derived here too, so the header
generator and the start-up hash check can never disagree.
"""
import copy
import hashlib
import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# dotted key -> (type, min, max, unit, label). Only values the Pi reads at run time belong here:
# anything compiled into the Arduinos (pins, polarity) needs a reflash and stays engineering-only.
# Chute angles are sent with every move (CHUTE,<pos>,<angle> to the motor node, or a Pi GPIO pulse), so they are operator values.
OPERATOR_KEYS = {
    "conveyor.speed_hz": (int, 100, 2000, "pulses/s", "Belt speed (higher = faster; re-check centering times after a change)"),
    "conveyor.entry_hold_s": (float, 0.0, 30.0, "s", "Wait after a fillet is placed before the belt starts"),
    "conveyor.camera_centering_s": (float, 0.0, 5.0, "s", "Extra belt run after the camera sensor (centres the fillet)"),
    "conveyor.voc_centering_s": (float, 0.0, 5.0, "s", "Extra belt run after the VOC sensor (centres the fillet)"),
    "conveyor.discharge_s": (float, 0.5, 10.0, "s", "Belt run that drops the fillet into the chute"),
    "conveyor.checkpoint_timeout_s": (float, 2.0, 25.0, "s", "Max time to reach the next station before a jam fault"),
    "conveyor.debounce_ms": (int, 10, 500, "ms", "IR sensor debounce (ignore flickers shorter than this)"),
    "pins.pi.manual_ir": (bool, None, None, "", "Manual mode: operator taps the stations (off = automatic, the IR sensors detect the fillet)"),
    "conveyor.rearm_clear_s": (float, 0.0, 10.0, "s", "Entry must be clear this long before the next fillet"),
    "relays.light.settle_s": (float, 0.0, 10.0, "s", "Light warm-up before the photo"),
    "model.confidence_threshold": (float, 0.5, 0.999, "", "CNN confidence needed to trust FRESH/SPOILED"),
    "voc.warmup": (str, ("on", "off"), None, "", "Wait for gas sensor warm-up (off = inspect now; gas readings drift until the heaters are hot)"),
    "voc.warmup_min": (float, 0.0, 1440.0, "min", "Gas sensor heater warm-up before inspections"),
    "voc.pre_purge_s": (float, 0.0, 120.0, "s", "Fan on before gas sampling (clears old air)"),
    "voc.stabilize_s": (float, 0.0, 120.0, "s", "Fan off, let the gas settle before sampling"),
    "voc.sample_count": (int, 3, 200, "samples", "Gas readings per fillet"),
    "voc.sample_interval_ms": (int, 50, 5000, "ms", "Time between gas readings"),
    "voc.post_purge_s": (float, 0.0, 300.0, "s", "Fan on after sampling (cleans the chamber)"),
    "voc.sample_timeout_s": (float, 5.0, 600.0, "s", "Max time for gas sampling before a fault"),
    "voc.sensors.mq137.r0_kohm": (float, 0.0, 1000.0, "kΩ", "MQ-137 clean-air resistance R0 (0 = not calibrated)"),
    "voc.sensors.mq137.fresh_ratio_min": (float, 0.0, 20.0, "Rs/R0", "MQ-137: ratio at or above this = fresh (0 = off)"),
    "voc.sensors.mq137.spoiled_ratio_max": (float, 0.0, 20.0, "Rs/R0", "MQ-137: ratio at or below this = spoiled (0 = off)"),
    "voc.sensors.tgs2603.r0_kohm": (float, 0.0, 1000.0, "kΩ", "TGS2603 clean-air resistance R0 (0 = not calibrated)"),
    "voc.sensors.tgs2603.fresh_ratio_min": (float, 0.0, 20.0, "Rs/R0", "TGS2603: ratio at or above this = fresh (0 = off)"),
    "voc.sensors.tgs2603.spoiled_ratio_max": (float, 0.0, 20.0, "Rs/R0", "TGS2603: ratio at or below this = spoiled (0 = off)"),
    "fusion.voc_mode": (str, ("required", "advisory", "disabled"), None, "", "How much the gas result counts"),
    "fusion.disagreement": (str, ("review", "spoiled"), None, "", "Camera and gas disagree: send fillet to"),
    "fusion.anomaly_flag": (str, ("review", "spoiled"), None, "", "Bruise found on a fresh-looking fillet: send to"),
    "chute.angle_fresh": (int, 0, 180, "°", "Chute angle for the FRESH outlet (home)"),
    "chute.angle_review": (int, 0, 180, "°", "Chute angle for the REVIEW outlet"),
    "chute.angle_spoiled": (int, 0, 180, "°", "Chute angle for the SPOILED outlet"),
    "faults.max_cycle_s": (float, 30.0, 600.0, "s", "Max time for one fillet before a fault"),
}

UNO_DIGITAL = set(range(2, 14))
PI_BCM = set(range(4, 28))              # 2/3 are I2C (BME680)
CAMERA_BACKENDS = ("usb", "csi")


class ConfigError(Exception):
    def __init__(self, problems):
        super().__init__("; ".join(f"{k}: {r}" for k, r in problems))
        self.problems = problems


def get(cfg, dotted, default=KeyError):
    node = cfg
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            if default is KeyError:
                raise KeyError(dotted)
            return default
        node = node[part]
    return node


def _set(cfg, dotted, value):
    *parents, last = dotted.split(".")
    node = cfg
    for p in parents:
        node = node.setdefault(p, {})
    node[last] = value


def load(path, overrides_path=None, extra=None):
    """Read TOML, apply operator overrides (allow-listed) and `extra` (sim/tests).
    Returns (cfg, problems). Never raises on bad values: the caller decides."""
    path = Path(path)
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    problems = []
    conv = cfg.get("conveyor", {})
    if "speed_hz" not in conv and "step_hz" in conv:     # older config files: run at the compiled rate
        conv["speed_hz"] = conv["step_hz"]
    if overrides_path and Path(overrides_path).exists():
        try:
            ov = json.loads(Path(overrides_path).read_text())
        except (OSError, json.JSONDecodeError) as e:
            ov = {}
            problems.append(("operator_overrides.json", f"unreadable ({e})"))
        for k, v in ov.items():
            if k in OPERATOR_KEYS:
                _set(cfg, k, v)
            else:
                problems.append((k, "not an operator-editable key (ignored)"))
    for k, v in (extra or {}).items():
        _set(cfg, k, v)
    cfg["_base_dir"] = str(path.resolve().parent.parent)
    return cfg, problems + validate(cfg)


def resolve_path(cfg, rel):
    p = Path(rel)
    return p if p.is_absolute() else Path(cfg.get("_base_dir", ROOT)) / p


def check_operator_value(key, value):
    """Returns (coerced_value, None) or (None, reason)."""
    if key not in OPERATOR_KEYS:
        return None, "not operator-editable"
    typ, lo, hi, _, _ = OPERATOR_KEYS[key]
    if typ is bool:                      # bool("false") is True, so only real JSON true/false count
        return (value, None) if isinstance(value, bool) else (None, "must be true or false")
    if typ is str:
        return (value, None) if value in lo else (None, f"must be one of {list(lo)}")
    try:
        v = typ(value)
    except (TypeError, ValueError):
        return None, f"must be a {typ.__name__}"
    if typ is int and float(value) != v:
        return None, "must be a whole number"
    if not lo <= v <= hi:
        return None, f"must be between {lo} and {hi}"
    return v, None


def enabled_sensors(cfg):
    """[(name, sensor_cfg)] in file order — this order is also the firmware channel order."""
    return [(n, s) for n, s in get(cfg, "voc.sensors", {}).items() if s.get("enabled")]


def parse_adc(spec):
    """'ads1115:0'..'ads1115:3' -> 0..3 ; 'A0'..'A3' -> 100..103 (firmware channel code)."""
    if isinstance(spec, str):
        if spec.startswith("ads1115:") and spec[8:].isdigit() and 0 <= int(spec[8:]) <= 3:
            return int(spec[8:])
        if len(spec) == 2 and spec[0] == "A" and spec[1] in "0123":
            return 100 + int(spec[1])
    return None


def validate(cfg):
    p = []

    def need(key, typ=None, lo=None, hi=None, positive=False):
        try:
            v = get(cfg, key)
        except KeyError:
            p.append((key, "missing"))
            return None
        if typ is not None and not isinstance(v, typ) or isinstance(v, bool) and typ in (int, float, (int, float)):
            p.append((key, f"must be {getattr(typ, '__name__', 'a number')}"))
            return None
        if positive and not v > 0:
            p.append((key, "must be > 0"))
        if lo is not None and v < lo or hi is not None and v > hi:
            p.append((key, f"must be between {lo} and {hi}"))
        return v

    num = (int, float)
    need("nodes.motor.port", str)
    need("nodes.sensor.port", str)
    for k in ("baud", "heartbeat_ms", "node_timeout_ms", "pi_timeout_ms", "ack_timeout_ms", "hello_timeout_s"):
        need(f"link.{k}", num, positive=True)
    need("link.retries", int, 0, 10)
    hb, nt = get(cfg, "link.heartbeat_ms", 0), get(cfg, "link.node_timeout_ms", 0)
    if isinstance(hb, num) and isinstance(nt, num) and nt < 3 * hb:
        p.append(("link.node_timeout_ms", "must be at least 3 x heartbeat_ms"))

    # --- pins
    pi_pins = {}
    if not isinstance(get(cfg, "pins.pi.estop_pressed_high", True), bool):
        p.append(("pins.pi.estop_pressed_high", "must be true or false"))
    for k in ("entry_ir", "cnn_ir", "voc_ir", "estop_status", "exit_ir", "chute_servo"):
        v = need(f"pins.pi.{k}", int)
        if v is None or (k in ("exit_ir", "chute_servo") and v == -1):   # chute_servo -1 = servo on the motor node D-pin
            continue
        if v not in PI_BCM:
            p.append((f"pins.pi.{k}", f"BCM {v} is not usable (allowed 4-27)"))
        elif v in pi_pins:
            p.append((f"pins.pi.{k}", f"duplicate of pins.pi.{pi_pins[v]}"))
        pi_pins[v] = k
    need("pins.pi.ir_active_low", bool)
    if not isinstance(get(cfg, "pins.pi.manual_ir", False), bool):
        p.append(("pins.pi.manual_ir", "must be true or false"))

    for node, keys in (("motor_node", ("step", "dir", "hold_off", "servo", "light_relay", "estop_sense")),
                       ("sensor_node", ("fan_relay",))):
        used = {}
        for k in keys:
            v = need(f"pins.{node}.{k}", int)
            if v is None or (k == "estop_sense" and v == -1):
                continue
            if v not in UNO_DIGITAL:
                p.append((f"pins.{node}.{k}", f"D{v} is not usable (allowed D2-D13)"))
            elif v in used:
                p.append((f"pins.{node}.{k}", f"duplicate of pins.{node}.{used[v]}"))
            used[v] = k

    for r in ("light", "fan"):
        if not isinstance(get(cfg, f"relays.{r}.active_low", None), bool):
            p.append((f"relays.{r}.active_low", "relay polarity must be declared (true/false)"))
    need("relays.light.settle_s", num, 0, 10)
    need("relays.light.max_on_s", num, positive=True)
    if get(cfg, "relays.fan.fault_state", None) not in ("on", "off"):
        p.append(("relays.fan.fault_state", "must be 'on' or 'off'"))

    # --- conveyor
    # tone() has a 31 Hz floor; above 8 kHz its toggle interrupt starts to starve the firmware loop
    need("conveyor.step_hz", int, 31, 8000)
    need("conveyor.start_hz", int, 31, 8000)
    need("conveyor.ramp_ms", int, 10, 5000)
    need("conveyor.speed_hz", int, 31, 4000)            # run-time belt rate, sent with every BELT FWD
    need("conveyor.fwd_dir_high", bool)
    sh, st = get(cfg, "conveyor.step_hz", None), get(cfg, "conveyor.start_hz", None)
    if isinstance(sh, int) and isinstance(st, int) and st > sh:
        p.append(("conveyor.start_hz", "must not exceed conveyor.step_hz"))
    for k in ("entry_hold_s", "camera_centering_s", "voc_centering_s", "rearm_clear_s"):
        need(f"conveyor.{k}", num, 0, 60)
    for k in ("debounce_ms", "checkpoint_timeout_s", "discharge_s", "max_belt_run_s"):
        need(f"conveyor.{k}", num, positive=True)
    ct, mr = get(cfg, "conveyor.checkpoint_timeout_s", 0), get(cfg, "conveyor.max_belt_run_s", 0)
    cen = max(get(cfg, "conveyor.camera_centering_s", 0), get(cfg, "conveyor.voc_centering_s", 0))
    if all(isinstance(x, num) for x in (ct, mr, cen)) and ct + cen >= mr:
        p.append(("conveyor.max_belt_run_s", "must exceed checkpoint_timeout_s + centering time"))
    dis = get(cfg, "conveyor.discharge_s", 0)
    if isinstance(dis, num) and isinstance(mr, num) and dis >= mr:
        p.append(("conveyor.discharge_s", "must be less than max_belt_run_s"))

    # --- chute
    angles = [need(f"chute.angle_{a}", int, 0, 180) for a in ("fresh", "review", "spoiled")]
    if None not in angles and len(set(angles)) != 3:
        p.append(("chute.angle_*", "the three chute angles must be different"))
    need("chute.travel_ms", num, positive=True)
    need("chute.settle_ms", num, 0, 5000)

    # --- camera / model
    if get(cfg, "environment.bme680_address", None) not in (0x76, 0x77):
        p.append(("environment.bme680_address", "must be 0x76 or 0x77 (set by the SDO pin; see i2cdetect -y 1)"))
    if get(cfg, "camera.backend", None) not in CAMERA_BACKENDS:
        p.append(("camera.backend", f"must be one of {list(CAMERA_BACKENDS)}"))
    need("camera.width", int, positive=True)
    need("camera.height", int, positive=True)
    need("camera.capture_timeout_s", num, positive=True)
    need("camera.capture_retries", int, 0, 5)
    lo, hi = need("camera.min_mean", num, 0, 255), need("camera.max_mean", num, 0, 255)
    if lo is not None and hi is not None and lo >= hi:
        p.append(("camera.min_mean", "must be less than camera.max_mean"))
    need("camera.min_sharpness", num, 0)
    roi = get(cfg, "anomaly.roi", [0.0, 0.0, 1.0, 1.0])
    nums = isinstance(roi, list) and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in roi)
    if not (nums and (len(roi) == 4 and roi[0] < roi[2] and roi[1] < roi[3] or len(roi) == 8)):
        p.append(("anomaly.roi", "must be [x0, y0, x1, y1] (x0 < x1, y0 < y1) or 4 corners [x, y, x, y, x, y, x, y], all 0-1"))
    bg = get(cfg, "anomaly.bg_ab", [])
    if not (isinstance(bg, list) and (bg == [] or len(bg) == 2 and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 255 for v in bg))):
        p.append(("anomaly.bg_ab", "must be [] or [a, b] with values 0-255"))
    need("camera.exposure", int, 0, 5000)          # 0 = camera decides (auto)
    need("camera.gain", int, 0, 100)
    wb = need("camera.wb_temperature", int, 0, 6500)   # 0 = auto white balance
    if wb and wb < 2800:
        p.append(("camera.wb_temperature", "must be 0 (auto) or between 2800 and 6500"))
    labels = need("model.labels", list)
    if labels is not None:
        if len(labels) != len(set(labels)) or not {"fresh", "spoiled"} <= set(labels):
            p.append(("model.labels", "must be unique and contain 'fresh' and 'spoiled'"))
    need("model.input_size", int, 32, 1024)
    need("model.confidence_threshold", num, 0.5, 0.999)
    need("model.inference_timeout_s", num, positive=True)
    need("model.startup_timeout_s", num, positive=True)
    if get(cfg, "model.trained_on_camera", None) not in CAMERA_BACKENDS:
        p.append(("model.trained_on_camera", f"must be one of {list(CAMERA_BACKENDS)}"))
    mp = get(cfg, "model.path", None)
    if not isinstance(mp, str):
        p.append(("model.path", "missing"))
    elif not get(cfg, "_skip_model_check", False) and not resolve_path(cfg, mp).exists():
        p.append(("model.path", f"file not found: {resolve_path(cfg, mp)}"))

    # --- VOC
    if get(cfg, "voc.warmup", None) not in ("on", "off"):
        p.append(("voc.warmup", 'must be "on" or "off"'))
    for k in ("warmup_min", "pre_purge_s", "stabilize_s", "post_purge_s"):
        need(f"voc.{k}", num, 0, 1440)
    need("voc.sample_count", int, 3, 200)
    need("voc.sample_interval_ms", num, 50, 10000)
    need("voc.sample_timeout_s", num, positive=True)
    need("voc.circuit_v", num, positive=True)
    sens = enabled_sensors(cfg)
    chans = {}
    for name, s in sens:
        code = parse_adc(s.get("adc"))
        if code is None:
            p.append((f"voc.sensors.{name}.adc", "must be 'ads1115:0'..'ads1115:3' or 'A0'..'A3'"))
        elif code in chans:
            p.append((f"voc.sensors.{name}.adc", f"same input as {chans[code]}"))
        else:
            chans[code] = name
        for k in ("rl_kohm", "valid_min_v", "valid_max_v", "stuck_sigma_v", "r0_kohm",
                  "fresh_ratio_min", "spoiled_ratio_max"):
            need(f"voc.sensors.{name}.{k}", num, 0)
        if s.get("valid_min_v", 0) >= s.get("valid_max_v", 0):
            p.append((f"voc.sensors.{name}.valid_min_v", "must be less than valid_max_v"))
        fmin, smax = s.get("fresh_ratio_min", 0), s.get("spoiled_ratio_max", 0)
        if fmin and smax and smax >= fmin:
            p.append((f"voc.sensors.{name}.spoiled_ratio_max", "must be below fresh_ratio_min"))
    mvs = need("voc.min_valid_sensors", int, 1, 8)
    if mvs is not None and mvs > len(sens):
        p.append(("voc.min_valid_sensors", f"is {mvs} but only {len(sens)} sensors are enabled"))

    # --- fusion
    mode = get(cfg, "fusion.voc_mode", None)
    if mode not in ("required", "advisory", "disabled"):
        p.append(("fusion.voc_mode", "must be required | advisory | disabled"))
    if mode == "required":
        calibrated = [n for n, s in sens if s.get("r0_kohm") and (s.get("fresh_ratio_min") or s.get("spoiled_ratio_max"))]
        if mvs is not None and len(calibrated) < mvs:
            p.append(("fusion.voc_mode", f"'required' needs r0_kohm and ratio thresholds on at least "
                                         f"{mvs} sensors (have {calibrated or 'none'})"))
    for k in ("disagreement", "anomaly_flag"):
        if get(cfg, f"fusion.{k}", None) not in ("review", "spoiled"):
            p.append((f"fusion.{k}", "must be 'review' or 'spoiled'"))
    need("fusion.allow_unvalidated_camera", bool)

    need("faults.max_resets_per_hour", int, 1, 100)
    need("faults.max_cycle_s", num, positive=True)
    need("dashboard.port", int, 0, 65535)
    need("dashboard.update_ms", num, positive=True)
    need("cloud.enabled", bool)
    need("cloud.host", str)
    need("cloud.port", int, 1, 65535)
    need("cloud.topic", str)
    need("cloud.publish_ms", num, positive=True)
    return p


def firmware_values(cfg):
    """{node: {DEFINE: value}} — everything the Arduinos are compiled with."""
    lo = lambda b: 1 if b else 0
    sens = enabled_sensors(cfg)
    motor = {
        "PIN_STEP": get(cfg, "pins.motor_node.step"), "PIN_DIR": get(cfg, "pins.motor_node.dir"),
        "PIN_HOLD_OFF": get(cfg, "pins.motor_node.hold_off"), "PIN_SERVO": get(cfg, "pins.motor_node.servo"),
        "PIN_LIGHT": get(cfg, "pins.motor_node.light_relay"),
        "PIN_ESTOP_SENSE": get(cfg, "pins.motor_node.estop_sense"),
        "LIGHT_ACTIVE_LOW": lo(get(cfg, "relays.light.active_low")),
        "LIGHT_MAX_ON_MS": int(get(cfg, "relays.light.max_on_s") * 1000),
        "BELT_STEP_HZ": get(cfg, "conveyor.step_hz"), "BELT_START_HZ": get(cfg, "conveyor.start_hz"),
        "BELT_RAMP_MS": get(cfg, "conveyor.ramp_ms"), "FWD_DIR_HIGH": lo(get(cfg, "conveyor.fwd_dir_high")),
        "MAX_BELT_RUN_MS": int(get(cfg, "conveyor.max_belt_run_s") * 1000),
        "NODE_TIMEOUT_MS": int(get(cfg, "link.node_timeout_ms")),
        "CHUTE_TRAVEL_MS": int(get(cfg, "chute.travel_ms")),
    }
    sensor = {
        "PIN_FAN": get(cfg, "pins.sensor_node.fan_relay"),
        "FAN_ACTIVE_LOW": lo(get(cfg, "relays.fan.active_low")),
        "FAN_FAULT_ON": lo(get(cfg, "relays.fan.fault_state") == "on"),
        "NODE_TIMEOUT_MS": int(get(cfg, "link.node_timeout_ms")),
        "N_CHANNELS": len(sens),
        "CHANNELS": "{" + ", ".join(str(parse_adc(s["adc"])) for _, s in sens) + "}",
    }
    return {"motor": motor, "sensor": sensor}


def firmware_hash(cfg, node):
    vals = firmware_values(cfg)[node]
    return hashlib.sha1(json.dumps(vals, sort_keys=True).encode()).hexdigest()[:8]


def config_hash(cfg):
    clean = {k: v for k, v in cfg.items() if not k.startswith("_")}
    return hashlib.sha1(json.dumps(clean, sort_keys=True, default=str).encode()).hexdigest()[:10]


def with_overrides(cfg, overrides):
    out = copy.deepcopy(cfg)
    for k, v in overrides.items():
        _set(out, k, v)
    return out
