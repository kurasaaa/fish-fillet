# System Requirements

Status: **Phase 1, revision 2 (2026-10-21) — incorporates user answers.** Values marked PROVISIONAL derive from assumptions in [DESIGN_ASSUMPTIONS.md](DESIGN_ASSUMPTIONS.md); USER-CONFIRMED values come from the user.

Requirement IDs are stable; later documents, tests and code must trace to them.

## 1. Scope

A bench-scale, stop-and-go conveyor prototype, built on the user's **owned conveyor**, that inspects one raw fish fillet at a time with (1) a camera + CNN station and (2) a VOC sensing station, fuses the results using a **runtime-selected species profile**, and physically routes the fillet to FRESH, SPOILED or REJECT/HOLD with a dedicated actuator. Academic research/demonstration prototype, not a certified food-processing machine.

## 2. Product envelope

| Parameter | Design range | Status |
|---|---|---|
| Species | Any; operator selects the species profile | USER-CONFIRMED |
| Fillet length | 100–250 mm (machine envelope; each profile narrows it) | PROVISIONAL (A-02) |
| Fillet width | 50–120 mm | PROVISIONAL |
| Fillet thickness | 5–30 mm | PROVISIONAL |
| Fillet mass | 50–400 g | PROVISIONAL |
| Surface | wet, glossy, skin-on or off | PROVISIONAL |
| Fillet temperature | 0–10 °C (chilled) | UNCONFIRMED (A-05) |
| Ambient | 25–35 °C, ≤ 90 % RH | PROVISIONAL |

## 3. Functional requirements

| ID | Requirement |
|---|---|
| FR-01 | Classify each fillet as FRESH, SPOILED or UNCERTAIN and physically route it to the FRESH, SPOILED or REJECT/HOLD output. |
| FR-02 | Each fillet receives a unique inspection ID at first detection; every measurement, decision and sort command carries it. |
| FR-03 | The conveyor shall not reverse to sort; a dedicated actuator and separator are used. |
| FR-04 | Startup verifies controller link, Pi 4B, camera, model load, VOC acquisition and baseline, conveyor drive, chute homed, sensors clear, E-stop circuit, and a species profile loaded. Critical failure blocks operation with a specific fault. |
| FR-05 | Presence detection works on wet, glossy, variably coloured fillets independent of ambient light. |
| FR-06 | One physical fillet never creates more than one record (debounce + encoder windowing). |
| FR-07 | Fillet stopped and settled before capture; enclosed, LED-only diffuse lighting (NoIR camera); image validated (exposure, fillet present, fully in frame, centred) before inference. |
| FR-08 | CNN output = class + confidence from the actual trained model; no performance claimed without a labelled independent test set. |
| FR-09 | Transfer to the VOC station by encoder-measured distance (step count cross-checked by idler pulse counter). Fillet arrival at the tunnel is not independently sensed (S2 optional, D-15); positional errors are detected at the S3 window. |
| FR-10 | VOC station runs a fixed procedure (purge baseline → exposure → sample) and returns either valid features or INVALID(reason). No substituted values. |
| FR-11 | Temperature and RH at the VOC cell are recorded (MOS sensors are strongly T/RH dependent). |
| FR-12 | Decision only when both CNN and VOC results for the same ID are present and valid (unless the profile sets `voc_required: false` after gate G2). Missing, invalid, conflicting, timed-out or out-of-size data → UNCERTAIN → REJECT/HOLD. Never default to FRESH. |
| FR-13 | Thresholds live in versioned species profiles, labelled EXPERIMENTAL until validated. |
| FR-14 | The chute reaches its commanded position, confirmed by the position switch for that position, before the belt moves the fillet into the sort zone; otherwise stop and FAULT. |
| FR-15 | Sort result is **inferred**: S3 sees the fillet leave the belt while the chute-position switch remains made. Outlet confirmation sensors (O1–O3) are an optional upgrade; without them a fillet stuck in the chute or in the wrong outlet is not detected automatically (documented limitation, D-15). |
| FR-16 | Default (home / power-loss / fault) chute position is REJECT/HOLD. |
| FR-17 | Each completed cycle writes one record (CLAUDE.md §7 fields + species profile name/version/hash) plus image file. |
| FR-18 | Duplicate captures, duplicate sort commands and stale-measurement reuse are rejected by ID + sequence + timestamp checks ([STATE_MACHINE.md](STATE_MACHINE.md) §4). |
| FR-19 | The operator selects a species profile in READY with the machine empty; it cannot change mid-cycle. |
| FR-20 | A profile holds size limits, model file(s), VOC timing and thresholds, motion parameters and fusion policy ([CNN_AND_VOC_FUSION.md](CNN_AND_VOC_FUSION.md) §5). |
| FR-21 | For an UNVALIDATED profile, results are recorded and labelled UNVALIDATED and every fillet is routed to REJECT/HOLD. |

## 4. Performance requirements

| ID | Requirement | Value | Basis |
|---|---|---|---|
| PR-01 | Throughput, single-fillet mode | ≈ 36 fillets/h (cycle ≈ 100 s); ≥ 30/h minimum | USER-CONFIRMED acceptable; VOC timing unmeasured ([MECHANICAL_DESIGN.md](MECHANICAL_DESIGN.md) §5) |
| PR-02 | Belt speed / accel | ≤ 0.15 m/s, ≤ 0.5 m/s² (profile may lower) | No-slip limit ≈ 2.9 m/s² at μ = 0.3 |
| PR-03 | Stop repeatability at camera/VOC | ± 10 mm | PROVISIONAL |
| PR-04 | Capture → CNN result on Pi 4B | p95 ≤ 2.0 s — **to be measured (gate G1)** | Cycle budget |
| PR-05 | Chute move | ≤ 0.5 s for 40° | MECHANICAL_DESIGN §8 |
| PR-06 | E-stop → motion power removed | hardware path | SR-01 |
| PR-07 | Link loss → safe stop | ≤ 500 ms | NFR-04 |

## 5. Safety and hygiene requirements

| ID | Requirement |
|---|---|
| SR-01 | Hard-wired E-stop de-energises stepper driver and servo supply through relay K1, independent of software; restart needs a deliberate RESET. Not a certified safety function. |
| SR-02 | 230 VAC confined to the fused IEC inlet and enclosed PSU; PE bonded to frame; mains work by a qualified person. |
| SR-03 | Nip points at pulleys and chute pivot guarded. |
| SR-04 | No unprotected electrical equipment below the product zone or any drip path. |
| SR-05 | Product-contact add-ons (tunnel, chute, guides) removable for cleaning; plastics chosen for cleanability; **no food-contact compliance claimed** (owned belt material unknown, M-05). |
| SR-06 | Power loss: motion stops; no auto-resume; in-process fillets marked TRACKING_LOST and removed manually. |
| SR-07 | DC branch fusing at the PSU output for every rail (POWER_BUDGET §1). |

## 6. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-01 | Real-time motion, sensing and actuator control on the ESP32, independent of inference latency. |
| NFR-02 | Each subsystem testable alone with simulated inputs. |
| NFR-03 | Purchases ≤ **PHP 20,000** including contingency (USER-CONFIRMED). Current estimate PHP 19,355 ([BILL_OF_MATERIALS.md](BILL_OF_MATERIALS.md)). |
| NFR-04 | Link failure (heartbeat loss, CRC error burst, controller reset) → controller stops belt, chute to REJECT, reports fault. |
| NFR-05 | Free/open-source toolchain: FreeCAD, Blender, KiCad, Python. Ultralytics YOLO is AGPL-3.0 (academic use OK; source must be published if distributed). |
| NFR-06 | Local logs only; no credentials in the repository. |

## 7. Verification

Every requirement is **PENDING VERIFICATION**. The test matrix (CLAUDE.md §11) will be written in `docs/CALIBRATION_AND_TESTING.md` in a later phase.
