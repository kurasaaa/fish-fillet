"""VOC station evaluation: raw millivolts -> per-sensor validity and features -> verdict.

The firmware sends raw ADC millivolts only; every conversion lives here so there is one
copy of the constants. No ppm is computed: MQ-137/TGS2603 ppm curves need a defensible
calibration this project does not have yet. Features are mean V and, once r0 is
calibrated, Rs/R0. A verdict is produced only from configured, experimentally derived
ratio limits; otherwise verdict = None (valid data, no claim).
"""
import statistics

from .config import enabled_sensors, get


def rs_kohm(v, rl_kohm, vc):
    return rl_kohm * (vc - v) / v


def evaluate(cfg, samples):
    """samples: list of lists, one row per sample, one mV value per enabled sensor
    (firmware channel order = enabled_sensors order). Returns a dict + fault list."""
    vc = get(cfg, "voc.circuit_v")
    sensors, faults = {}, []
    for idx, (name, s) in enumerate(enabled_sensors(cfg)):
        raw = [row[idx] for row in samples if idx < len(row) and row[idx] is not None]
        vals = [v / 1000.0 for v in raw if v >= 0]
        d = {"n": len(vals), "valid": False, "reason": None, "mean_v": None, "sd_v": None,
             "rs_kohm": None, "ratio": None, "verdict": None}
        sensors[name] = d
        if len(vals) < len(raw):         # firmware sends -1 when the ADC did not answer
            d["reason"] = f"ADC read error on {s['adc']} ({len(raw) - len(vals)} samples) — ADS1115 missing or I2C fault"
            faults.append(("VOC-001", {"sensor": name, "detail": d["reason"]}))
            continue
        if len(vals) < 3:
            d["reason"] = f"only {len(vals)} samples"
            continue
        mean, sd = statistics.fmean(vals), statistics.pstdev(vals)
        d.update(mean_v=round(mean, 4), sd_v=round(sd, 5), min_v=min(vals), max_v=max(vals))
        if min(vals) < s["valid_min_v"]:
            d["reason"] = f"open circuit / no heater: {min(vals):.3f} V < {s['valid_min_v']} V"
        elif max(vals) > s["valid_max_v"]:
            d["reason"] = f"short or saturated: {max(vals):.3f} V > {s['valid_max_v']} V"
        elif s["stuck_sigma_v"] and sd < s["stuck_sigma_v"]:
            d["reason"] = "stuck"
            faults.append(("VOC-002", {"sensor": name, "sigma": f"{sd:.5f}", "n": len(vals)}))
            continue
        if d["reason"]:
            faults.append(("VOC-001", {"sensor": name, "detail": d["reason"]}))
            continue
        d["valid"] = True
        if s["rl_kohm"]:
            d["rs_kohm"] = round(rs_kohm(mean, s["rl_kohm"], vc), 3)
            if s["r0_kohm"]:
                d["ratio"] = round(d["rs_kohm"] / s["r0_kohm"], 4)
                # MOS sensors: more target gas -> lower Rs -> lower ratio
                if s["spoiled_ratio_max"] and d["ratio"] <= s["spoiled_ratio_max"]:
                    d["verdict"] = "spoiled"
                elif s["fresh_ratio_min"] and d["ratio"] >= s["fresh_ratio_min"]:
                    d["verdict"] = "fresh"

    n_valid = sum(d["valid"] for d in sensors.values())
    need = get(cfg, "voc.min_valid_sensors")
    complete = len(samples) >= get(cfg, "voc.sample_count")    # partial sampling is never a valid measurement
    valid = n_valid >= need and complete
    if n_valid < need:                   # incomplete sampling is reported separately (VOC-003)
        faults.append(("VOC-004", {"valid": n_valid, "need": need}))
    verdicts = [d["verdict"] for d in sensors.values() if d["valid"]]
    verdict = None
    if valid:
        if "spoiled" in verdicts:
            verdict = "spoiled"
        elif verdicts.count("fresh") >= need:
            verdict = "fresh"
    return {"valid": valid, "complete": complete, "n_valid": n_valid, "n_samples": len(samples), "verdict": verdict,
            "sensors": sensors, "raw_mv": samples}, faults
