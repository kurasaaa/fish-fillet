"""
Station 1 visual defect check: finds the fillet on the belt, then looks for
dark spots (bruises / blood spots) INSIDE the fillet only.

Based on the earlier anomaly_detector.py draft. Changes for this machine:
  - Background is the belt, not a white tray. Its Lab a*/b* is measured once
    from an empty-belt frame at INITIALIZING (`calibrate_background`) and
    passed in `AnomalyConfig.bg_ab`; the draft's auto-estimate is kept only
    as a fallback for bench images.
  - Images are downscaled to WORK_LONG_SIDE before analysis, so the pixel
    thresholds (tuned at 640x480 in the draft) mean the same thing at the
    Camera Module 3's full resolution.
  - Thresholds are EXPERIMENTAL (tuned on the draft's tray images, not on
    this rig or the NoIR camera). They belong in the species profile.

How the fillet is found:
  1. Colour distance (Lab a*/b*) of every pixel from the belt colour.
     Shading changes brightness, not colour, so belt shadows stay "belt".
  2. Automatic cut-off per image (Otsu), clamped to [min, max]_color_dist,
     so pale and orange flesh both segment.
  3. Drop very dark pixels and pixels bluer than the belt.
  4. Largest blob, holes filled (bruises inside stay part of it), smoothed.
Bruises are LOCAL dark dips (morphological black-hat) inside the fillet minus
an edge margin; broad lighting gradients and darker tail ends are ignored.

Verdicts: "clean", "flag_for_inspection", "invalid_input:<reason>".
"""
import cv2
import numpy as np
from dataclasses import dataclass
from typing import List, Optional, Tuple

REF_PIXELS = 640 * 480      # spot-area threshold is tuned for this and scaled
WORK_LONG_SIDE = 640        # analysis resolution (long image side, px)


@dataclass
class AnomalyConfig:
    # --- background (belt) ---
    bg_ab: Optional[Tuple[float, float]] = None   # belt Lab (a*, b*) from calibrate_background()

    # --- fillet segmentation ---
    dark_bg_L: int = 45               # Lab L below this = not lit / off the belt
    min_color_dist: float = 10.0      # lowest allowed colour cut-off (pale fish)
    max_color_dist: float = 40.0      # highest allowed colour cut-off (very orange fish)
    max_blue_shift: float = 6.0       # pixels this much bluer than the belt are never fish
    min_area_frac: float = 0.03       # fillet must cover 3%..90% of the scan area
    max_area_frac: float = 0.90
    roi: Tuple[float, ...] = (0.0, 0.0, 1.0, 1.0)   # scan area: x0,y0,x1,y1 or 4 corners x,y,... as image fractions (belt only)

    # --- bruise detection (draft orchestrator values; EXPERIMENTAL) ---
    edge_margin_px: int = 15          # at WORK_LONG_SIDE; ignore this band along the outline
    dark_delta_from_flesh: int = 65   # spot must be this much darker (Lab L) than flesh around it
    min_spot_area_px: int = 400       # at 640x480; scaled with image size
    max_spot_size_frac: float = 0.15  # largest spot diameter detected, fraction of image size
    local_window_frac: float = 0.25   # smoothing window for the fillet's brightness map


@dataclass
class Spot:
    bbox: Tuple[int, int, int, int]
    area_px: int
    centroid: Tuple[int, int]


@dataclass
class AnomalyResult:
    fillet_area_px: int               # at analysis resolution
    spots: List[Spot]
    total_spot_area_px: int
    area_pct: float                   # spot area / fillet area, resolution-independent
    verdict: str
    annotated_image: np.ndarray       # at analysis resolution
    mask: np.ndarray


def _scale_area(px, shape):
    return max(1, int(px * (shape[0] * shape[1]) / REF_PIXELS))


def _kernel(size):
    size = max(3, int(size) | 1)
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))


def _fill_holes(mask):
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(mask)
    cv2.drawContours(filled, contours, -1, 255, thickness=cv2.FILLED)
    return filled


def _to_work_size(bgr):
    long_side = max(bgr.shape[:2])
    if long_side <= WORK_LONG_SIDE:
        return bgr
    s = WORK_LONG_SIDE / long_side
    return cv2.resize(bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)


def calibrate_background(empty_belt_bgr: np.ndarray) -> Tuple[float, float]:
    """Belt (a*, b*) from an image of the empty belt under the hood lighting."""
    lab = cv2.cvtColor(cv2.GaussianBlur(_to_work_size(empty_belt_bgr), (5, 5), 0),
                       cv2.COLOR_BGR2LAB)
    lit = lab[:, :, 0] >= AnomalyConfig.dark_bg_L
    if np.count_nonzero(lit) < 1000:
        raise ValueError("empty-belt image too dark to calibrate background")
    return float(np.median(lab[:, :, 1][lit])), float(np.median(lab[:, :, 2][lit]))


def _estimate_tray_color(lab):
    """Draft fallback: bright low-colour pixels (white/grey tray)."""
    L = lab[:, :, 0].astype(np.float32)
    a = lab[:, :, 1].astype(np.float32)
    b = lab[:, :, 2].astype(np.float32)
    cand = (L > 110) & (np.hypot(a - 128, b - 128) < 18)
    if np.count_nonzero(cand) < 500:
        return 128.0, 128.0
    return float(np.median(a[cand])), float(np.median(b[cand]))


def roi_mask(shape, roi):
    """255 inside the scan area (the belt between its edges), 0 outside: lid, rails and curtain are never fillet.
    roi = (x0, y0, x1, y1) rectangle, or 4 corners (x, y, x, y, ...) for a tilted camera; image fractions."""
    h, w = shape[:2]
    m = np.zeros((h, w), np.uint8)
    if len(roi) == 8:
        pts = np.array([[round(roi[i] * (w - 1)), round(roi[i + 1] * (h - 1))] for i in (0, 2, 4, 6)], np.int32)
        cv2.fillPoly(m, [pts], 255)
        return m
    x0, y0, x1, y1 = roi
    m[int(round(y0 * h)):int(round(y1 * h)), int(round(x0 * w)):int(round(x1 * w))] = 255
    return m


def build_fillet_mask(bgr: np.ndarray, cfg: AnomalyConfig) -> np.ndarray:
    h, w = bgr.shape[:2]
    lab = cv2.cvtColor(cv2.GaussianBlur(bgr, (5, 5), 0), cv2.COLOR_BGR2LAB)
    L = lab[:, :, 0]
    a = lab[:, :, 1].astype(np.float32)
    b = lab[:, :, 2].astype(np.float32)

    inside = roi_mask(bgr.shape, cfg.roi) > 0
    belt = inside & (b < 128 - 8) & (L >= cfg.dark_bg_L)     # bluish pixels inside the belt area = the blue belt
    if cfg.bg_ab is not None:
        a0, b0 = cfg.bg_ab
    elif cfg.roi != (0.0, 0.0, 1.0, 1.0) and np.count_nonzero(belt) >= 2000:
        # measured in every photo: exposure / white balance drift moved the belt colour a lot between photos
        a0, b0 = float(np.median(a[belt])), float(np.median(b[belt]))
    else:
        a0, b0 = _estimate_tray_color(lab)
    dist = np.hypot(a - a0, b - b0)

    # 'bluer than the belt is never fish' is measured from neutral when the background is warm (red/orange sheet),
    # otherwise pale, neutral flesh would count as 'bluer' than a red background and be thrown away
    usable = (L >= cfg.dark_bg_L) & ((b - min(b0, 128.0)) > -cfg.max_blue_shift) & inside
    if np.count_nonzero(usable) < 1000:
        return np.zeros((h, w), np.uint8)

    # Otsu on lit, non-blue pixels only, so LED glow can't drag the cut-off up
    d8 = np.clip(dist[usable], 0, 255).astype(np.uint8).reshape(-1, 1)
    otsu, _ = cv2.threshold(d8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    thr = float(np.clip(otsu, cfg.min_color_dist, cfg.max_color_dist))

    cand = ((dist > thr) & usable).astype(np.uint8) * 255
    k = max(5, int(round(min(h, w) / 80)))
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, _kernel(k))
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, _kernel(k * 2))

    n, labels, stats, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
    if n <= 1:
        return np.zeros((h, w), np.uint8)
    blob = (labels == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))).astype(np.uint8) * 255

    blob = _fill_holes(blob)
    blob = cv2.morphologyEx(blob, cv2.MORPH_OPEN, _kernel(k * 2))   # trim thin spurs
    n, labels, stats, _ = cv2.connectedComponentsWithStats(blob, connectivity=8)
    if n <= 1:
        return np.zeros((h, w), np.uint8)
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return _fill_holes((labels == largest).astype(np.uint8) * 255)


def find_bruises(bgr: np.ndarray, fillet_mask: np.ndarray, cfg: AnomalyConfig):
    L = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)[:, :, 0].astype(np.int32)

    scan_mask = fillet_mask
    if cfg.edge_margin_px > 0:
        scan_mask = cv2.erode(fillet_mask, _kernel(cfg.edge_margin_px * 2 + 1))
    scan = scan_mask > 0
    flesh = L[scan]
    if flesh.size == 0:
        return [], np.zeros(L.shape, np.uint8)

    # Black-hat = "how much darker than the flesh right around it". Outside the
    # fillet, substitute the fillet's smoothed brightness so the belt next to
    # the edge isn't used as the reference.
    win = max(31, int(min(L.shape) * cfg.local_window_frac) | 1)
    m = (fillet_mask > 0).astype(np.float32)
    Lf = L.astype(np.float32)
    num = cv2.blur(Lf * m, (win, win))
    den = cv2.blur(m, (win, win))
    local = np.where(den > 1e-3, num / np.maximum(den, 1e-3), float(np.median(flesh)))
    Lfill = np.where(m > 0, Lf, local)

    k = max(15, int(min(L.shape) * cfg.max_spot_size_frac) | 1)
    depth = cv2.morphologyEx(Lfill, cv2.MORPH_CLOSE, _kernel(k)) - Lfill
    dark = np.where((depth > cfg.dark_delta_from_flesh) & scan, 255, 0).astype(np.uint8)
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, _kernel(5))
    dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, _kernel(9))

    min_area = _scale_area(cfg.min_spot_area_px, L.shape)
    n, labels, stats, cents = cv2.connectedComponentsWithStats(dark, connectivity=8)
    spots: List[Spot] = []
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area < min_area:
            continue
        x, y, w, h = (int(stats[i, cv2.CC_STAT_LEFT]), int(stats[i, cv2.CC_STAT_TOP]),
                      int(stats[i, cv2.CC_STAT_WIDTH]), int(stats[i, cv2.CC_STAT_HEIGHT]))
        spots.append(Spot((x, y, w, h), area, (int(cents[i][0]), int(cents[i][1]))))
    return spots, dark


def _label(img, text, color=(255, 255, 255)):
    cv2.putText(img, text, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(img, text, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2, cv2.LINE_AA)


def detect_anomalies(bgr: np.ndarray, cfg: AnomalyConfig = None) -> AnomalyResult:
    cfg = cfg or AnomalyConfig()
    bgr = _to_work_size(bgr)
    fillet_mask = build_fillet_mask(bgr, cfg)
    fillet_area = int(np.count_nonzero(fillet_mask))
    area_frac = fillet_area / float(max(1, np.count_nonzero(roi_mask(bgr.shape, cfg.roi))))
    annotated = bgr.copy()
    edge, _ = cv2.findContours(roi_mask(bgr.shape, cfg.roi), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(annotated, edge, -1, (255, 200, 0), 1)     # scan area

    if fillet_area == 0 or not (cfg.min_area_frac <= area_frac <= cfg.max_area_frac):
        _label(annotated, f"NO FILLET FOUND ({100 * area_frac:.1f}% of scan area)", (0, 0, 255))
        return AnomalyResult(fillet_area, [], 0, 0.0, "invalid_input:bad_area", annotated,
                             np.zeros(bgr.shape[:2], np.uint8))

    spots, dark_mask = find_bruises(bgr, fillet_mask, cfg)
    total = sum(s.area_px for s in spots)
    area_pct = 100.0 * total / fillet_area
    verdict = "flag_for_inspection" if spots else "clean"

    contours, _ = cv2.findContours(fillet_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(annotated, contours, -1, (0, 255, 0), 2)
    for s in spots:
        x, y, w, h = s.bbox
        cv2.rectangle(annotated, (x, y), (x + w, y + h), (0, 0, 255), 2)
        cv2.circle(annotated, s.centroid, 3, (0, 0, 255), -1)
    _label(annotated, f"{len(spots)} spot(s), {area_pct:.2f}% of fillet -> {verdict}")

    return AnomalyResult(fillet_area, spots, total, area_pct, verdict, annotated, dark_mask)


def run_anomaly_check(image_path: str, annotated_path: str, cfg: AnomalyConfig) -> dict:
    """Station 1 step after CNN inference. Never raises: any failure is an
    explicit invalid verdict, which the fusion policy treats as UNCERTAIN
    (the draft failed OPEN here; this machine must fail closed)."""
    try:
        bgr = cv2.imread(image_path)
        if bgr is None:
            return {"verdict": "invalid_input:unreadable_image"}
        r = detect_anomalies(bgr, cfg)
        cv2.imwrite(annotated_path, r.annotated_image)
        return {"verdict": r.verdict, "spot_count": len(r.spots),
                "spot_area_pct": round(r.area_pct, 3), "annotated_path": annotated_path}
    except Exception as e:      # recorded, never silently passed
        return {"verdict": f"invalid_input:error:{type(e).__name__}"}
