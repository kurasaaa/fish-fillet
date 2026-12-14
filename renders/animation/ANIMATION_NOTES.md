# Operating-cycle animation: notes and assumptions

Deterministic kinematic animation (CLAUDE.md §6.3). It is **not** a physics simulation. Every dimension comes from `docs/MECHANICAL_DESIGN.md` rev 2 and is **PROVISIONAL**: the owned conveyor has not been measured yet (A-20, M-14). The video's footer says this. CNN and VOC results in the video are **simulated inputs, not test results**.

## Files

| File | What it is |
|---|---|
| `make_animation.py` | Source. Builds the whole scene, the timeline and the captions, then saves the .blend |
| `fish_sorter_cycle.blend` | Generated scene (editable; regenerate it from the script rather than hand-editing) |
| `fish_sorter_cycle.mp4` | 1280×720, 30 fps, H.264, about 65.5 s (1967 frames) |

Rebuild and render (Blender 5.2, EEVEE, about 0.7 s per frame on this machine):

```
"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b --factory-startup --python make_animation.py
"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b fish_sorter_cycle.blend -a
```

## What the video shows

The video follows STATE_MACHINE.md §2–§3 with one fillet in the machine at a time (D-01). It runs three fillets:

1. Fillet 1 → **FRESH**: the chute turns to −40°. This cycle is shown in full, with cuts to Station 1, Station 2 and the chute.
2. Fillet 2 → **SPOILED**: the chute turns to +40°.
3. Fillet 3: CNN says fresh and VOC is on the spoiled side. That is a conflict, so `rule_v0` gives UNCERTAIN → **REJECT/HOLD** at 0°, the home position, and the chute does not move.

Each cycle runs READY (LOAD lamp on, operator places the fillet) → DETECTING_FILLET (the S1 beam turns red when blocked) → CAMERA_POSITIONING (centre at x = 700, settle) → IMAGE_CAPTURE (field-of-view highlight) → CNN_INFERENCE ("YOLO-n-cls on Pi 4B") → TRANSFER_TO_VOC (450 mm) → VOC_MEASUREMENT (fan stops, headspace column appears, sensor caps glow) → DECISION → POSITION_FOR_SORTING (the chute turns and the matching microswitch lights green) → SORTING (belt runs, S3 blocks and clears, the fillet drops into the funnel, slides down the chute and falls into the bin) → VERIFYING_OUTPUT → CYCLE_COMPLETE (the chute returns to REJECT/home). A caption names the current state on screen the whole time.

### Time compression (every case is stated in the caption)

| Item | Real (docs) | Shown |
|---|---|---|
| MOS warm-up / initial baseline | up to 60 min | 3 s caption, skipped |
| Belt motion, fillet 1 | 0.15 m/s | 1× |
| Belt motion, fillets 2–3 | 0.15 m/s | 2× (keeps the video near 65 s) |
| CNN inference | ≤ 2 s target | 1.5 s |
| Wait for VOC purge baseline (fillets 2–3) | ≈ 44 s | 1 s |
| VOC equilibrate + sample | ≈ 40 s | 4 s (fillet 1), 3 s (fillets 2–3) |
| Chute move | 0.5 s | 0.5 s |
| Output hold | 2 s | 1.5 s |

## Assumptions and mismatches with the docs

1. **Gas sensors.** The task and `CNN_AND_VOC_FUSION.md` §4 (D-24) give **TGS2603 + MQ-137** + AHT20, and the animation uses those. `MECHANICAL_DESIGN.md` §7 and `SYSTEM_ARCHITECTURE.md` (rev 2, as read on 2026-10-21) still say MQ-135. Those docs need updating. This animation does not edit them.
2. **Validated profile.** Per D-23, the machine ships with no VALIDATED species profile. With an UNVALIDATED profile, every fillet would go to REJECT. To show both FRESH and SPOILED, the demo assumes a validated profile, and the first READY caption says so.
3. **Chute axis location.** The docs say the vertical axis is "through its inlet funnel under the head pulley" but give no coordinates. The model uses an axis at x = 1680 mm (180 mm past the head pulley centre) so the fixed funnel clears the pulley. The chute floor's top surface is at z = 700 mm at the axis. Both values are assumed.
4. **Chute.** 300 mm long from the axis, 150 mm inside width, 50 mm sides, 35° incline, so the outlet radius is 246 mm, as in the docs. The fixed inlet funnel is Ø280 mm at the top and Ø200 mm at the bottom. The docs say "250 mm wide"; the top was made slightly larger so the tilted fillet fits through it without intersecting.
5. **Outlet side.** FRESH −40° is drawn toward the operator/front (−y) and SPOILED +40° toward the rear. The docs do not say which side is which.
6. **Bins.** The three outlet funnels in MECH §2 are left out. The bins sit directly below the outlets (radius 260–500 mm from the axis, 160 mm wide, 420 mm tall, on the floor). Bin size is not specified in the docs.
7. **Conveyor frame.** The owned conveyor is unknown, so it is drawn as a generic 40×40 rail frame with four legs, braces and a slider bed. Belt top 850 mm, centres 1500 mm, belt 200 mm, pulleys Ø50 (A-20).
8. **Curtains.** The hood blackout curtains and the tunnel PVC strips stop 35 mm above the belt so the rigid fillet passes under them without intersecting. Real curtains are flexible and reach the belt.
9. **See-through panels.** The front wall of the camera hood and the front of the VOC cell are drawn translucent so the inside is visible. In the real design the hood is opaque (NoIR camera).
10. **Capture highlight.** The yellow field-of-view pyramid at capture is only a visual marker. Per MECH §6 the LEDs run continuously on DC with no strobe. A small point light inside the hood stands in for the LED/diffuser lighting.
11. **Enclosure and controls.** The electrical enclosure (340×160×300 mm, orange, drip roof) is on rear posts above the load zone. A rear cable tray runs along the frame. The front control box holds the E-stop, CYCLE START, RESET and the LOAD lamp. Sizes and positions are assumed; the docs only say "rear, above belt level" and "buttons at front".
12. **Fillet.** A tapered ellipsoid, 200 × 90 × 22 mm (inside A-02). Fillet 2 is coloured duller to suggest spoilage. The colour has no diagnostic meaning.
13. **Inspection IDs.** The IDs in the captions are illustrative, in the documented format.
14. **Cut-out S2 and outlet sensors.** These are not modelled, consistent with D-15.
15. **Left-out details:** nip guards, motor/coupling cover, drip tray, acrylic lens window, CSI cable, individual wires, the ADS1115 board, and the ESP32 (none of these are drawn; only the Pi 4B box on the hood roof is shown).

## Limitations

- **Hand-placed motion.** The fillet path off the head pulley, into the funnel, down the chute and into the bin is a set of hand-placed linear keyframes, not a physics simulation. Sliding at 35° depends on wet friction that has not been measured (M-04).
- **S1/S3 beam colours** are worked out from the fillet's keyframed x-position. The chute switch indicators are worked out from the chute angle. Neither is a sensor model.
- **Geometry check was visual.** I compared stills and a top-down debug render by eye. I did not run an automated interference check, and the CAD assembly in `cad/` (FreeCAD) does not exist yet. When it does, this scene should import that geometry instead of using primitives.
