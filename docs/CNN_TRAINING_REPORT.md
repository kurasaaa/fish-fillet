# CNN Training Report: YOLO11n-cls (fresh / no_fish / spoiled)

Trained 2026-11-06 on the development PC (CPU). Status: **SOFTWARE_TESTED on held-out images. Not tested on a real fillet with the conveyor camera.** Do not quote these figures as conveyor performance.

Reproduce: `tools/train_freshness_yolo.py` (build, train, eval, seed 13). No-fish frame list: `tools/no_fish_captures.txt`.
Models: `models/fillet_yolo11n_cls.pt`, and `models/fillet_yolo11n_cls_ncnn_model` for the Pi. `models/final_model.keras` (V1) is kept.

## Data

| Class | Source | Label evidence |
|---|---|---|
| fresh | trout dataset days 1-3, `jpg` folders | TVC 4.16, 4.46, 5.48 log CFU/g, CSV label Fresh |
| spoiled | trout dataset days 6-7, `jpg` folders | TVC 7.75, 7.86 log CFU/g, CSV label Spoiled |
| no_fish | 30 first-prototype frames with no fillet (hand-reviewed), plus synthetic empty-board images | direct inspection |

- Days 4-5 are excluded by project decision. Their TVC (5.56, 6.08) is the borderline zone, so **these scores do not show performance on borderline fillets.**
- TVC is one value per day, not per fillet.
- 62 fillets were photographed on each day, meat (M) and skin (S) side, 584 images used. The split is **by fillet**: 41 train, 9 validation, 12 test. The build stops if a fillet appears in two splits.
- Fillets were cut out and pasted on real belt frames ("belt composites") so that the belt alone does not mean no_fish. These are synthetic, not camera images of fillets on the belt.

## Results (confidence threshold 0.80 not applied unless stated)

Test images: fresh/spoiled originals and composites from the 12 unseen fillets; 8 real no-fish frames; 60 empty-board images.

| Test | New YOLO | V1 MobileNetV2 on the same images |
|---|---|---|
| Unseen fillets, original photos | 114/118 = **96.6 %** (95 % CI 91.5-99.1) | 101/118 = 85.6 % |
| Unseen fillets, belt composites | 106/118 = **89.8 %** (82.9-94.6) | 76/118 = 64.4 % |
| **Unseen fillets AND unseen days, original photos** (2 models) | 81/94 = **86.2 %** (77.5-92.4) | 78/94 = 83.0 % |
| Unseen fillets and unseen days, belt composites | 83/94 = 88.3 % (80.0-94.0) | 50/94 = 53.2 % |
| No fillet present | 67/68 = 98.5 % (92.1-100) | 0/68 |
| Fillet wrongly called no_fish | 0 in all three runs | not possible |

Use the **86.2 %** row as the honest estimate. Each label was shot in its own session, so the unseen-day test is the one that limits the model to learning spoilage rather than the session.

The V1 column is an upper bound: which images V1 was trained on is unknown, and it may have seen these fillets.

At threshold 0.80 on the main test set, 279 of 304 images are answered and 97.5 % of those are correct; the other 25 go to REVIEW. One spoiled test image was passed as fresh at that threshold (`orig_day7_3-13_M`, 0.875). A hand-review frame with no fillet was called fresh at 0.82 (`capture_20261003_164548_788`).

Confidence intervals treat images as independent. They are not: all come from 12 test fillets, 5 days and one batch, so the true uncertainty is larger.

## Speed

Median inference on the PC: YOLO 6.5 ms, V1 129 ms. **The Pi 4B time has not been measured.** PyTorch and NCNN agree on 304 of 304 test images (maximum confidence difference 0.000004), in separate processes.

## Limits

1. **No real fillet from the conveyor camera exists.** All 34 fish images saved by the first prototype show a phone or a printout. The model labels those as fish (33/34), so it cannot tell a picture of fish from a fish.
2. Rainbow trout only. Not validated for tilapia.
3. DSLR photos on a white board, so colour differs from the webcam. The Pi Camera NoIR is untested.
4. `model.trained_on_camera = "usb"` keeps the machine running for bench work. It does not mean the model is validated on that camera.

## Next step

Photograph 30 or more real fillets on the belt with the installed camera and light, fresh and spoiled with TVC or another independent label, and retest before quoting accuracy. Add those images to training afterwards, with new fillets held out.

YOLO is licensed AGPL-3.0: acceptable for this open academic project, but closed commercial use needs an Ultralytics licence.
