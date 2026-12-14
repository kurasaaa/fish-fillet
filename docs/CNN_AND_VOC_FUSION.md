> **V2 policy in force (2026-10-30), implemented in `fishline/fusion.py`. It replaces rule_v0 and the species profiles described below.**
>
> Outcomes: FRESH / SPOILED / REVIEW (= chute outlet). In order:
> 1. CNN invalid (capture/inference failure, unknown label) → REVIEW. Camera ≠ the model's training camera → REVIEW (unless `allow_unvalidated_camera`). Confidence < `model.confidence_threshold` → REVIEW.
> 2. `voc_mode` = `required` or `advisory` and the VOC station is invalid (fewer than `min_valid_sensors` valid, incomplete sampling, fillet not on VOC_IR) → REVIEW. A broken station is never read as "no spoilage".
> 3. `required` and the VOC has no verdict (no calibration, or between limits) → REVIEW.
> 4. CNN spoiled → SPOILED, unless `required` and VOC says fresh → `disagreement` (REVIEW, or SPOILED if configured).
> 5. CNN fresh: VOC spoiled (required **or** advisory) → `disagreement`. Defect scan flagged → `anomaly_flag` (REVIEW). Defect scan invalid/not run → REVIEW. Otherwise → FRESH.
>
> VOC verdicts come only from configured Rs/R0 limits per sensor (`fresh_ratio_min`, `spoiled_ratio_max`), which must be derived from labelled experiments. The shipped config has none, so VOC is **advisory**: it can veto a FRESH, but it cannot confirm one. An exhaustive test (`tests/test_units.py::test_fusion_never_fresh_without_complete_evidence`) checks every input combination for rule zero: no FRESH without complete, agreeing evidence.

# CNN, VOC Features, Species Profiles and Fusion

Status: **Phase 1 rev 2 plan.** No model has been trained, exported or benchmarked in this project. No accuracy, confidence or latency figure is claimed anywhere until it is measured and recorded here with its test conditions. Decisions: D-13, D-16, D-17, D-22, D-23 in [DESIGN_ASSUMPTIONS.md](DESIGN_ASSUMPTIONS.md).

## 1. Vision model plan

| Item | Plan |
|---|---|
| Baseline | Existing TensorFlow model (USER-CONFIRMED, not optimised). Keep it unchanged as the **measured baseline**: run it on the same held-out test set and the same Pi 4B for latency |
| Primary model | Ultralytics YOLO **nano classification** (e.g. `yolo11n-cls` or the current nano `-cls` model at training time), classes `fresh`, `spoiled`. Uses the same image-level labels as the TF model, so the comparison is fair |
| Optional model | Ultralytics YOLO **nano detection**, single class `fillet`. Used **only for image validation**: exactly one fillet, fully inside the FOV margin, centred within tolerance. The crop is then passed to the classifier. Not used to decide freshness |
| Why not detection with fresh/spoiled classes | Needs bounding-box labels on every image and couples localisation errors to the freshness decision. Can be revisited once a box-labelled dataset exists |
| Fallback image validation | If no detection model: classical segmentation against the blue belt (colour threshold + largest contour) — cheap and deterministic |
| Export / runtime on Pi 4B | **NCNN** (primary; Ultralytics docs list Detect and Classify as supported for NCNN export: `yolo export model=<model>.pt format=ncnn`). **TFLite** (secondary, also benchmarks the TF baseline on the same runtime family). ONNX Runtime as a third option if either fails |
| Licence | Ultralytics YOLO is **AGPL-3.0**: acceptable for an academic project whose source is published; any closed or commercial use needs an Ultralytics Enterprise licence. NCNN and TFLite runtimes have their own licences (check before redistribution) |
| Software | Python 3 on Raspberry Pi OS 64-bit, picamera2/libcamera, OpenCV, `ncnn` Python bindings or Ultralytics runtime, `tflite-runtime`. Versions pinned in Phase 5 |

### NoIR camera consequences (Camera Module 3 NoIR, owned)

- No IR-cut filter: any near-IR light (sunlight, incandescent, some heaters) shifts colour and contrast. The camera hood must be **fully enclosed with blackout curtains**; lighting is **white LEDs only** (A-23: verify with test images).
- Auto white balance off; fixed colour gains and exposure set during calibration against the reference card in the FOV; settings stored in the species-independent camera calibration file.
- **Training data must come from this camera, under this hood and lighting.** Images from other cameras (including whatever trained the existing TF model) are domain-shifted; they can be used for pre-training only, and the TF baseline must be evaluated on rig images to be comparable.

### Dataset rules

- Labels defined by an external reference (e.g. storage time at known temperature, sensory panel, or lab TVB-N) — to be stated by the user (Q-16). The machine's own output is never used as a label.
- Split **by fish/batch, not by image**, so the same fillet never appears in both training and test sets.
- One dataset per species profile; a species without its own test set stays UNVALIDATED.

## 2. Pipeline per fillet

capture (locked settings) → reference-card exposure check → fillet validation (detector or segmentation) → crop/resize to model input → classifier → `class`, `confidence`, `model_id`, `image_sha256` stored under the inspection ID → **visual defect scan** (§2.1) on the same raw image → `anomaly_verdict`, `spot_count`, `spot_area_pct`, annotated image path stored under the same ID.

### 2.1 Visual defect (bruise / dark-spot) scan — D-25, EXPERIMENTAL

Code: [software/vision/anomaly_detector.py](../software/vision/anomaly_detector.py), ported from the user's draft at the user's request. Classical OpenCV, no model; it runs on every fillet after the classifier, on the Pi, while the ESP32 holds the belt.

- Segments the fillet by Lab colour distance from the **belt colour**, measured once from an empty-belt frame at INITIALIZING (`calibrate_background`), then flags local dark dips (morphological black-hat) inside the fillet minus an edge margin.
- The image is downscaled to a 640 px long side first, so the pixel thresholds are independent of camera resolution.
- Output: `clean`, `flag_for_inspection`, or `invalid_input:<reason>` (no fillet found, unreadable image, error). It never raises and never substitutes a pass.
- Thresholds (`dark_delta_from_flesh` 65, `min_spot_area_px` 400 @ 640×480, `edge_margin_px` 15) come from the draft's white-tray rig. They are **EXPERIMENTAL** on this belt, under this hood and with the NoIR camera, and move into the species profile (§5).
- A dark spot is a quality defect, not spoilage evidence. It does not make a fillet SPOILED (§6 step 6).
- Validation needed: labelled images of bruised vs clean fillets from this rig. Report detection precision/recall and the false-flag rate per species. Natural dark tissue (e.g. the bloodline in tuna and bangus) is expected to false-flag until it is tuned per profile.
- Runtime is not yet measured on the Pi 4B; include it in the G1 timing (§3) as a separate stage.

## 3. Gate G1 — latency test on the Raspberry Pi 4B

Purpose: decide whether the Pi 4B can run the chosen models within PR-04 (end-to-end p95 ≤ 2.0 s). Results to be recorded in `docs/CALIBRATION_AND_TESTING.md` (later phase); nothing is assumed now.

| Item | Specification |
|---|---|
| Hardware | The owned Pi 4B (record RAM, Q-11), official-rated 5.1 V/3 A supply or the project buck, heatsink fitted (passive; record if a fan is added), Raspberry Pi OS 64-bit, CPU governor recorded |
| Models | TF baseline (TFLite, FP32 and INT8 if convertible); YOLO-n-cls (NCNN, TFLite); optional YOLO-n detect (NCNN) at 320 and 640 input |
| Input | 50 real rig images (or representative images if the rig is not built), fixed order |
| Procedure | Load model; 10 warm-up runs (discarded); 200 timed runs per configuration; time separately: capture, preprocess, inference, postprocess, total; run once idle and once with the ESP32 serial link and logging active |
| Recorded | p50, p95, max latency; CPU temperature at start/end; throttling flag (`vcgencmd get_throttled`); peak RAM; supply voltage reading |
| Pass | End-to-end (capture → result) p95 ≤ 2.0 s, no throttling over a 30-minute soak at 1 inference per 100 s plus a 5-minute back-to-back burst |
| Fail actions | Smaller input size → INT8 quantisation → drop the detector (use segmentation) → laptop fallback (Q-08) |

## 4. VOC features and validity

Sensors (D-24, USER-CONFIRMED): TGS2603 (A0), MQ-137 (A1), 5V_SENS monitor via divider (A2), spare (A3) on ADS1115; AHT20 for T/RH.

| Item | Definition |
|---|---|
| Baseline | Mean Rs over the last 10 s of fan purge with ambient air, immediately before the fillet enters the tunnel |
| Features per MOS channel (TGS2603, MQ-137) | `ratio = Rs_min / Rs_baseline`, `slope` over the first 10 s of exposure, `auc` of (1 − Rs/Rs_baseline) over the sample window; plus T and RH mean during sampling |
| Validity checks (any failure → VOC = INVALID(reason)) | 5V_SENS within 5.0 ± 0.2 V; no ADC saturation; Rs_baseline inside the sensor's recorded clean-air range; baseline drift over purge window below a limit set from data; expected sample count received; T/RH sensor responding and in range; sample timestamps after this ID's tunnel-arrival event |
| Warm-up | New sensors burned in ≥ 48 h (MQ-137: Winsen preheat "over 48 hours"; TGS-series: ≥ 2 days before Figaro test conditions). Daily start: heaters on until baseline drift is below limit (INITIALIZING) |

Limitation (kept in every revision): datasheet target gases are **manufacturer-stated detection capability** only. **Correlation** with freshness and a **validated classification** must be shown per species with labelled samples. MQ-137 is NH3-targeted, but Winsen publishes no cross-sensitivity data beyond organic amines; its response to other volatiles (alcohols, humidity) must be measured. Fish spoilage NH3 levels in a diluted tunnel headspace may sit near or below the 5 ppm bottom of its stated range — gate G2 decides.

## 5. Species profiles

The operator selects a profile in READY (machine empty). The selection cannot change mid-cycle. Each record stores profile name, version and SHA-256.

Stored as one file per species (YAML, created in Phase 5), fields:

| Field group | Fields |
|---|---|
| Identity | `name`, `version`, `validation_status` (`UNVALIDATED` / `VALIDATED`), `validation_report` (path; required when VALIDATED), `notes` |
| Size limits | `length_mm` [min, max], optional `width_mm` from image; must lie inside the machine envelope (A-02); out-of-range → UNCERTAIN |
| Vision | `classifier_model` path, `runtime` (ncnn/tflite), `input_size`, `class_map`, `tau_cnn` (EXPERIMENTAL until validated), optional `detector_model` |
| Defect scan | `anomaly_enabled`, `dark_delta_from_flesh`, `min_spot_area_px`, `edge_margin_px` (EXPERIMENTAL until validated, §2.1) |
| VOC | `equilibrate_s`, `sample_s`, `purge_s`, feature thresholds `tau_voc` per feature (EXPERIMENTAL until validated), `voc_required` (true/false; false only if G2 showed VOC non-discriminating for this species) |
| Motion / sorting | belt `speed_mps`, `accel_mps2` (lower for slippery species), sort `extra_travel_mm`; outlet angles are machine constants, not per-species |
| Fusion | `policy` name and version (§6) |

**Safe default for unvalidated species (D-23):** a profile with `validation_status: UNVALIDATED` runs the full inspection and stores all CNN/VOC results (useful for building the dataset), but the final outcome is forced to `UNCERTAIN_UNVALIDATED` and the fillet is routed to **REJECT/HOLD**. A profile can only be marked VALIDATED with a linked report containing the metrics in §7. The machine ships with no VALIDATED profile.

## 6. Provisional fusion policy `rule_v0` (EXPERIMENTAL)

Input: CNN (class, confidence), defect-scan verdict, VOC features + validity, profile. Code: [software/fusion/rule_v0.py](../software/fusion/rule_v0.py); tests: [tests/test_anomaly_and_fusion.py](../tests/test_anomaly_and_fusion.py).

1. If profile UNVALIDATED → `UNCERTAIN_UNVALIDATED` (REJECT).
2. If CNN invalid/timeout, or (`voc_required` and VOC INVALID), or size out of range → `UNCERTAIN` (REJECT).
3. `cnn_fresh` = class fresh and confidence ≥ `tau_cnn`; `cnn_spoiled` = class spoiled and confidence ≥ `tau_cnn`.
4. `voc_fresh` = all features on the fresh side of `tau_voc`; `voc_spoiled` = any feature beyond its spoiled threshold.
5. SPOILED if `cnn_spoiled` and `voc_spoiled`, or `voc_spoiled` with CNN not fresh; **conflict or low confidence → UNCERTAIN (REJECT)**.
6. Otherwise a fresh candidate (`cnn_fresh` and `voc_fresh`) becomes FRESH **only if the defect scan is `clean`**. `flag_for_inspection` → `DEFECT_HOLD` (REJECT, for manual inspection). Scan invalid or missing → `UNCERTAIN` (REJECT). The user's draft failed open here; this design fails closed.

Thresholds have no scientific value until set from labelled data. A trained fusion model (e.g. logistic regression on CNN confidence + VOC features) may replace `rule_v0` only after it is shown to improve on both single-sensor approaches (§7).

## 7. Evaluation (per species)

Report for camera-only, VOC-only and fused systems separately, on an independent test set: confusion matrix, precision, recall and F1 per class, rate of UNCERTAIN outcomes, and the **spoiled-classified-as-fresh** rate (the safety-critical error). Accuracy alone is not reported. The TF baseline and YOLO model are compared on the same test set.
