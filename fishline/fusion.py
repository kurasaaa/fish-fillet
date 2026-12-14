"""Decision fusion (PROVISIONAL policy, docs/CNN_AND_VOC_FUSION.md).

Pure function — no hardware — so the policy can be replaced without touching the
machine. Outcomes map 1:1 to chute outlets: FRESH, SPOILED, REVIEW.
Rule zero: missing, invalid or uncertain evidence never becomes FRESH.
"""
FRESH, SPOILED, REVIEW = "FRESH", "SPOILED", "REVIEW"


def decide(fcfg, cnn, anomaly, voc):
    """
    fcfg:    the [fusion] config section
    cnn:     {"valid", "label", "confidence", "confident", "domain_ok"}
    anomaly: {"verdict": "clean" | "flag_for_inspection" | "invalid_input:..." | "not_run"}
    voc:     {"valid", "verdict": "fresh" | "spoiled" | None}
    returns (outcome, [reasons])
    """
    mode = fcfg["voc_mode"]
    on_conflict = SPOILED if fcfg["disagreement"] == "spoiled" else REVIEW

    if not cnn.get("valid"):
        return REVIEW, ["camera/CNN result missing or invalid"]
    if not cnn.get("domain_ok") and not fcfg["allow_unvalidated_camera"]:
        return REVIEW, ["camera differs from the model's training camera (not validated)"]
    if not cnn.get("confident"):
        return REVIEW, [f"CNN confidence {cnn.get('confidence', 0):.2f} below threshold"]

    label = cnn["label"]
    if label == "no_fish":
        return REVIEW, [f"CNN sees no fillet at the camera station ({cnn['confidence']:.2f})"]
    voc_ok = bool(voc.get("valid"))
    v = voc.get("verdict") if voc_ok else None
    reasons = [f"CNN {label} ({cnn['confidence']:.2f})"]

    if mode != "disabled" and not voc_ok:
        # advisory still means the station must work: a broken VOC station is not "no evidence of spoilage"
        return REVIEW, reasons + ["VOC station data invalid/incomplete"]
    if mode == "required":
        if v is None:
            return REVIEW, reasons + ["VOC required but no verdict (between limits)"]
    if mode == "disabled":
        reasons.append("VOC disabled")
    else:
        reasons.append(f"VOC {v or 'no verdict'}" + ("" if mode == "required" else " (advisory)"))

    if label == "spoiled":
        if mode == "required" and v == "fresh":
            return on_conflict, reasons + ["CNN/VOC disagree"]
        return SPOILED, reasons

    if label != "fresh":
        return REVIEW, reasons + [f"unknown label {label!r}"]
    # CNN says fresh: VOC may only confirm or veto
    if mode != "disabled" and v == "spoiled":
        return on_conflict, reasons + ["CNN/VOC disagree"]
    verdict = (anomaly or {}).get("verdict", "not_run")
    if verdict == "flag_for_inspection":
        return (SPOILED if fcfg["anomaly_flag"] == "spoiled" else REVIEW), reasons + ["visual defect (bruise/spot) found"]
    if verdict != "clean":
        return REVIEW, reasons + [f"defect scan unavailable ({verdict})"]
    return FRESH, reasons + ["defect scan clean"]
