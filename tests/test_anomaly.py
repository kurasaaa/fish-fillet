"""Synthetic-image checks for the anomaly detector (fusion is tested in test_units.py).
Synthetic images prove the code path only, not detection performance on fish."""
import cv2
import numpy as np

from fishline.vision.anomaly_detector import (AnomalyConfig, calibrate_background,
                                              detect_anomalies, run_anomaly_check)

BELT = (170, 110, 40)      # BGR blue belt
FLESH = (120, 160, 230)    # BGR salmon-ish flesh


def _scene(fillet=True, bruise=False, size=(2304, 1296)):
    w, h = size            # full-res-like frame, exercises the downscale
    img = np.full((h, w, 3), BELT, np.uint8)
    if fillet:
        cv2.ellipse(img, (w // 2, h // 2), (w // 4, h // 5), 0, 0, 360, FLESH, -1)
    if bruise:
        cv2.circle(img, (w // 2, h // 2), h // 18, (40, 40, 60), -1)
    return img


def _cfg():
    return AnomalyConfig(bg_ab=calibrate_background(_scene(fillet=False)))


def test_clean_fillet():
    assert detect_anomalies(_scene(), _cfg()).verdict == "clean"


def test_bruise_flagged():
    r = detect_anomalies(_scene(bruise=True), _cfg())
    assert r.verdict == "flag_for_inspection" and len(r.spots) == 1


def test_empty_belt_invalid():
    assert detect_anomalies(_scene(fillet=False), _cfg()).verdict.startswith("invalid_input")


def test_unreadable_image_fails_closed(tmp_path):
    out = run_anomaly_check(str(tmp_path / "missing.png"), str(tmp_path / "a.jpg"), _cfg())
    assert out["verdict"].startswith("invalid_input")


