# Design Assumptions, Missing Requirements and Decision Log

Labels used across the project:

- **USER-CONFIRMED** — stated by the user (rev 2, 2026-10-21). **USER-CONFIRMED (owned)** = hardware the user already has.
- **VERIFIED** — checked against a manufacturer datasheet/document (source cited).
- **DISTRIBUTOR** — from a distributor/retailer listing or search summary only; confirm against the manufacturer datasheet.
- **UNVERIFIED** — engineering estimate or recollection; confirm before use.
- **PROVISIONAL** — design value chosen without measurement; must be replaced by a measurement.
- **TBC** — to be confirmed by the user.
- **UNCONFIRMED** — earlier assumption the user has not yet answered; kept as-is.

## 1. Project baseline

- Project directory inspected 2026-10-20: contained only `CLAUDE.md`. Clean standalone project (CLAUDE.md §1).
- **Revision 3 (2026-10-21):** user confirmed VOC sensors TGS2603 + MQ-137 (D-24 supersedes D-16); BOM re-balanced.
- **Revision 2 (2026-10-21):** the user answered Q-01..Q-04 and declared owned hardware. This revision supersedes several rev-1 decisions (see §4). Rev-1 entries are kept, marked SUPERSEDED.

### Owned hardware — USER-CONFIRMED (owned)

| Item | Known | TBC |
|---|---|---|
| Raspberry Pi 4 Model B | owned | RAM size (4 GB assumed) — Q-11 |
| Raspberry Pi Camera Module 3 **NoIR** | owned | standard (75°) or wide (120°) lens — Q-13 |
| ESP32 development board | owned | variant (ESP32-WROOM-32 DevKit assumed) and USB-UART chip — Q-12 |
| Arduino board | owned (spare, not used in the design) | model — Q-18 |
| Conveyor belt system | owned | all dimensions, pulley Ø, belt material, existing drive — M-14 |
| Existing 24 V supply | owned but makeshift — **replaced** in the BOM | — |
| Stepper motor + driver | to be rebuilt; **new parts in BOM** (D-19) | — |

## 2. Assumptions

| ID | Assumption | Value used | Status | Impact if wrong |
|---|---|---|---|---|
| A-01 | Species | **Any species**, selected by the operator at runtime via a species profile (D-23) | USER-CONFIRMED | Profiles, validation workload |
| A-02 | Machine design envelope for fillets (union of all species to be supported) | L 100–250, W 50–120, T 5–30 mm | PROVISIONAL | Belt width, FOV, tunnel, chute |
| A-03 | Fillet mass | 50–400 g | PROVISIONAL | Torque (minor) |
| A-04 | Surface | Wet, glossy, skin-on or off | PROVISIONAL | Sensor choice, glare |
| A-05 | Fillets arrive chilled 0–10 °C | — | UNCONFIRMED | Condensation; VOC emission |
| A-06 | Ambient 25–35 °C, ≤ 90 % RH | — | PROVISIONAL | MOS drift |
| A-07 | Operator hand-loads one fillet when the Pi UI shows LOAD | single-fillet mode | UNCONFIRMED (Q-05) | Tracking |
| A-08 | Existing model: TensorFlow, not optimised; to be upgraded to Ultralytics YOLO (D-22). Architecture, input size and dataset provenance unknown | — | USER-CONFIRMED (TF exists, YOLO wanted) / details TBC (Q-16) | Gate G1 |
| A-09 | Belt–slider friction (wet) | μ = 0.5 | PROVISIONAL | Torque |
| A-10 | Fillet–belt friction (wet) | μ = 0.3 | PROVISIONAL | Accel limit |
| A-11 | Belt areal mass | 2.0 kg/m² | PROVISIONAL (owned belt, M-14) | Torque (minor) |
| A-12 | Pulley mass | 0.6 kg each | PROVISIONAL (M-14) | Torque (minor) |
| A-13 | Lumped bearing/flex losses | 3 N | PROVISIONAL | Torque |
| A-14 | Swivel chute mass / radius of gyration | 0.6 kg / 0.12 m (conservative; HDPE chute ≈ 0.3 kg) | PROVISIONAL | Actuator torque |
| A-15 | Swivel friction torque | 0.10 N·m | PROVISIONAL | Actuator torque |
| A-16 | VOC timing | equilibrate 10 s, sample 30 s, purge 60 s | PROVISIONAL (M-09) | Throughput |
| A-17 | Mains | 230 VAC 60 Hz | PROVISIONAL | PSU |
| A-18 | Pi 4B load | ≈ 7.5 W typical, 15.3 W envelope (official 5.1 V/3 A PSU rating) | UNVERIFIED load / DISTRIBUTOR rating | Power budget |
| A-19 | Stepper driver supply current | 1.5 A cont / 3 A peak at 24 V (conservative; chopper drives draw less than phase current at low speed) | UNVERIFIED | PSU sizing |
| A-20 | Owned conveyor geometry | Rev-1 provisional layout kept: 1500 mm centres, 200 mm belt, Ø50 pulleys | PROVISIONAL until M-14 | Everything mechanical |
| A-21 | Throughput | ≈ 36 fillets/h acceptable for the prototype | USER-CONFIRMED | PR-01 |
| A-22 | Budget | ≤ PHP 20,000 for everything not owned, contingency included | USER-CONFIRMED | BOM scope |
| A-23 | White phosphor LEDs emit little near-IR, so a NoIR camera under LED-only light gives usable colour after white-balance calibration | — | UNVERIFIED — check with test images | Vision |

## 3. Critical missing physical requirements (measure before fabrication)

| ID | Measurement / information | How | Blocks |
|---|---|---|---|
| M-01 | First species to validate and its fillet form | User (Q-17) | First profile |
| M-02 | Fillet L/W/T and mass, ≥ 30 samples per species | Ruler, calipers, scale | Profile size limits; envelope |
| M-03 | Wet fillet–belt and belt–slider friction on the **owned** belt | Inclined-plane test | Torque, accel |
| M-04 | Minimum chute angle for wet fillet slide on the chute material | Tilt test | Chute geometry |
| M-05 | Owned belt material and any food-contact documentation | Inspect / supplier marking | Hygiene claims |
| M-06 | Thin fillet edges vs through-beam spot size | Bench test | Detection |
| M-07 | Existing TF model: architecture, input size, classes, training images source | User | Baseline, G1 |
| M-08 | G1 latency on the Pi 4B (CNN_AND_VOC_FUSION.md §3) | Benchmark | Inference choice |
| M-09 | VOC response/recovery on real fresh vs aged fillets | Bench experiment | Cycle time, feasibility |
| M-10 | Signal strength with passive diffusion cell vs pumped sampling | Bench experiment | D-17 fallback |
| M-11 | Stepper pull-out torque at operating speed (motor curve) | Datasheet | Motor final selection |
| M-12 | Real current of Pi 4B, stepper driver, LEDs, servo | Bench measurement | PSU, fuses |
| M-13 | Workspace: floor space, outlet, water/drain | User (Q-09) | Enclosure, hygiene |
| **M-14** | **Owned conveyor:** belt width and length, pulley centre distance, drive and idler pulley Ø and face width, shaft Ø and keyway/flat, bearing type, belt top height, frame material and section, side-guard presence, tensioning method, existing motor mount pattern, belt thickness and condition, slider bed or rollers under belt, available space at both ends | Tape, calipers, photos | Drive torque (T scales with pulley radius), station layout, motor mount, CAD |

## 4. Decision log

Rev-1 entries are kept; SUPERSEDED entries point to their replacement.

| ID | Decision | Status | Rejected alternatives | Reason | Trace |
|---|---|---|---|---|---|
| D-01 | Stop-and-go indexing conveyor, one fillet in machine | ACTIVE | Continuous FIFO tracking | Stationary capture, VOC dwell, provable ID association | FR-06, FR-09 |
| D-02 | NEMA 23 stepper direct drive + 600 PPR idler encoder | **AMENDED by D-19** (encoder) | DC gearmotor; AC + VFD | Holding torque at standstill; encoder detects slip | MECH §4 |
| D-03 | Omron E3Z-T61 through-beams at S1, S2, S3 + outlet sensors O1–O3 | **SUPERSEDED by D-15** | Diffuse IR, retro-reflective, ultrasonic | Colour/gloss independence | FR-05 |
| D-04 | Raspberry Pi 5 8 GB for inference | **SUPERSEDED by D-13** | Laptop, Jetson, accelerator | — | — |
| D-05 | Raspberry Pi Pico 2 controller | **SUPERSEDED by D-14** | ESP32, STM32, Mega, PLC | — | — |
| D-06 | TGS2602 + TGS2603 + BME688 | **SUPERSEDED by D-16** | MQ-series, electrochemical, PID | — | — |
| D-07 | Tunnel + pumped headspace to remote cell with carbon zero-air purge | **SUPERSEDED by D-17** | Sensors over belt; sealed hood | — | — |
| D-08 | 3-position swivel chute (FRESH −40° / REJECT 0° home / SPOILED +40°) | ACTIVE | Paddle, pneumatic pusher, 2-flap chute, belt reversal (forbidden) | Gravity moves the fillet; tiny actuator torque; REJECT is fail-safe | FR-01, FR-16 |
| D-09 | Feetech STS3215 serial servo with encoder readback | **SUPERSEDED by D-18** | Hobby servo | — | — |
| D-10 | Single 24 V SMPS (240 W class) + DC-DC rails; E-stop relay on motion rail | **AMENDED by D-20** | Separate PSUs | One mains entry, selective E-stop | SR-01 |
| D-11 | New aluminium extrusion frame; stainless food-contact parts | **SUPERSEDED by D-21** | Welded stainless | — | — |
| D-12 | CAD: FreeCAD 1.1 → Blender 5.2; KiCad 10 | ACTIVE | CadQuery, OpenSCAD | Installed, free, editable | CLAUDE.md §6.2 |
| D-13 | **Raspberry Pi 4B (owned) as supervisor and CPU inference host**, conditional on gate G1 run on the Pi 4B | ACTIVE | Buy Pi 5 (≈ ₱7–10 k, breaks budget); accelerator; laptop (fallback if G1 fails) | Owned; the ≤ 2 s budget is loose; NCNN/TFLite CPU runtimes target ARM | A-22, PR-04 |
| D-14 | **ESP32 (owned, ESP32-WROOM-32 DevKit assumed) as real-time controller**: PCNT for belt-travel counting, RMT (or MCPWM) for step pulses, LEDC for servo PWM, external ADS1115 for VOC, USB serial to Pi 4B | ACTIVE | Buy Pico 2 / STM32 | Owned; has hardware pulse counter and pulse generators; internal ADC is non-linear so not used for VOC | NFR-01, A-22 |
| D-15 | **Two generic M18 through-beam pairs: S1 (detect + length) and S3 (leaving belt).** S2 and O1–O3 moved to optional | ACTIVE | Omron E3Z-T61 (≈ ₱3.5 k each); diffuse IR (gloss-dependent) | Through-beam principle kept for robustness; generic parts for cost. **Cost of cut:** transfer to VOC confirmed only by encoder (fillet slip relative to belt detected late, at S3); sort outlet inferred from chute-position switches + S3, not confirmed by outlet sensors (wrong-outlet or stuck-in-chute not detected) | FR-09, FR-15 |
| D-16 | **VOC: Figaro TGS2603 + Winsen MQ-135 + AHT20 (T/RH)** on ADS1115 | **SUPERSEDED by D-24** | Keep TGS2602 (+₱900), BME688 (+₱1.2 k) | TGS2603 targets TMA/methyl mercaptan (fish-relevant). MQ-135 is a cheap, broad NH3/alcohol/benzene channel: **low selectivity, heater ≤ 950 mW (Winsen) vs 280 mW for TGS2602, needs > 48 h preheat**. AHT20 supplies T/RH for compensation only | FR-10, FR-11 |
| D-17 | **Passive diffusion sensor cell on the tunnel roof** (stainless mesh / membrane splash barrier), fan purge with ambient air between fillets | ACTIVE | Pumped sampling with carbon zero-air (+≈ ₱2 k, optional upgrade) | Cost. **Cost of cut:** baseline is ambient air, not zero air (room odours/humidity shift baseline); response slower and less repeatable; sensor closer to moisture. Fallback if M-10 fails: optional pumped kit | FR-10 |
| D-18 | **Hobby servo DS3218-class (6 V) + 3 sealed microswitches** confirming each chute position | ACTIVE | STS3215 with encoder (+≈ ₱2.2 k incl. adapter) | Torque adequate (MECH §8). **Cost of cut:** no load/position telemetry; a stall is only detected as "switch not reached in time"; extra switches to mount and seal | FR-14 |
| D-19 | **Stepper rebuilt with new NEMA 23 (≈ 1.2 N·m class, 56 mm) + DM542-class driver**; encoder replaced by **slotted disc + slot sensor** on the idler shaft (PCNT) | ACTIVE (motor final after M-14 pulley Ø) | 600 PPR encoder (+≈ ₱800) | Slip/jam detection needs only coarse resolution (≈ 3.9 mm per edge on Ø50) vs ±15 mm windows; positioning uses step count | MECH §4 |
| D-20 | **24 V 150 W class PSU** (new load); rails: 24 V (stepper via K1, LEDs, sensors), 5.1 V Pi buck (Pi 4B → USB → ESP32), 6 V servo buck (via K1), 5 V sensor buck | ACTIVE | 240 W PSU (rev-1 load); separate 5 V logic buck | Smaller load after Pi 5/12 V removal; ESP32 powered over the Pi's USB link avoids back-feed between two 5 V sources | POWER_BUDGET |
| D-21 | **Reuse owned conveyor frame/belt/pulleys**; add-on parts in HDPE/PP/coroplast, not stainless | ACTIVE | Stainless sheet fabrication (≈ ₱6 k) | Budget. **Cost of cut:** plastics scratch and harbour residue sooner; coroplast hood is not washable long-term; no food-contact claim possible | SR-05 |
| D-22 | **Ultralytics YOLO nano classification** as primary CNN; optional YOLO nano **detection** (single class "fillet") for image validation; export to **NCNN** (primary) and TFLite (secondary); existing TF model kept as measured baseline | ACTIVE | Keep TF only; detection-only with fresh/spoiled boxes | Image-level labels suffice for cls and match the TF baseline for a fair comparison; detection adds box labelling cost but validates presence/centring. **Licence: Ultralytics is AGPL-3.0** — fine for an academic open project; closed/commercial use needs an Enterprise licence | FR-07, FR-08 |
| D-23 | **Per-species profiles** selected at runtime; unvalidated species → sorted to REJECT with results labelled UNVALIDATED | ACTIVE | Single global model/thresholds | Any-species requirement; prevents unvalidated thresholds from producing FRESH/SPOILED outputs | FR-19..FR-21 |
| D-24 | **VOC: Figaro TGS2603 + Winsen MQ-137 (ammonia) + AHT20** on ADS1115 — **USER-CONFIRMED** (rev 3, 2026-10-21) | ACTIVE | MQ-135 (broad, ₱400 cheaper) | MQ-137 targets NH3 (5–500 ppm, Winsen) and Winsen lists organic amines such as TMA — both spoilage-relevant, more targeted than MQ-135. Same heater class (≤ 900–950 mW, 5.0 ± 0.1 V, > 48 h preheat), so power and AFE are unchanged except RL. **Cost:** +₱400; forced the budget cuts in BILL_OF_MATERIALS §D (passive Pi heatsink, no panel LEDs, hood from reused board). **Risk:** headspace NH3 may be below 5 ppm; cross-sensitivity unpublished | FR-10, FR-11 |
| D-25 | **Visual defect (bruise/dark-spot) scan after the CNN** at Station 1, classical OpenCV, ported from the user's own draft (`fish-fillet-qc-line/raspberry_pi/anomaly_detector.py`) — **USER-REQUESTED** 2026-10-26, an explicit exception to the CLAUDE.md §1 no-reuse rule; only that one module was reused | ACTIVE | No defect check; a YOLO defect detector (needs box-labelled bruise data) | Cheap, needs no new hardware or labels to run. Changes from the draft: belt-colour calibration instead of a white tray, a fixed analysis resolution, and it **fails closed** (the draft failed open). A flagged fillet → `DEFECT_HOLD` (REJECT), never SPOILED. Thresholds EXPERIMENTAL | FR-07, FR-08 |

## 5. Decision gates

- **G1 — Compute (Pi 4B):** procedure in [CNN_AND_VOC_FUSION.md](CNN_AND_VOC_FUSION.md) §3. Pass if end-to-end p95 ≤ 2.0 s. Fail → reduce input size / model, then laptop fallback (Q-08).
- **G2 — VOC feasibility per species:** fresh vs aged fillets in a mock tunnel before the VOC station is finalised. No repeatable separation → VOC is reported as non-discriminating for that species, not tuned to fit.
- **G3 — Geometry:** M-02, M-03, M-04, M-14 measured before cutting brackets, hood, tunnel and chute.

## 6. Questions for the user

Answered (rev 2): Q-01 species → any, runtime-selectable; Q-02 → TF model exists, YOLO upgrade; Q-03 → ₱20,000 ceiling; Q-04 → ≈ 36/h accepted.

| ID | Question | Status / assumption kept |
|---|---|---|
| Q-05 | Manual one-at-a-time loading acceptable? | UNCONFIRMED — assumed yes |
| Q-06 | Third REJECT/HOLD output acceptable? | UNCONFIRMED — assumed yes (also needed for unvalidated species) |
| Q-07 | Incomplete-data fillets auto-routed to REJECT (vs stop for manual removal)? | UNCONFIRMED — auto-REJECT assumed |
| Q-08 | Laptop available as G1 fallback? | UNCONFIRMED |
| Q-09 | Site: floor space, outlet, water/drain? | UNCONFIRMED |
| Q-10 | Demonstration-only samples (not re-entering food chain)? | UNCONFIRMED — assumed demo-only |
| Q-11 | Pi 4B RAM size? | TBC — 4 GB assumed |
| Q-12 | ESP32 board variant and USB-UART chip (CP2102 / CH340)? | TBC — ESP32-WROOM-32 DevKit assumed |
| Q-13 | Camera Module 3 NoIR: standard or wide lens? | TBC — standard assumed |
| Q-14 | Owned conveyor measurements (M-14) and photos; is there an existing motor mount? | Needed for Phase 3 |
| Q-15 | Is a microSD card for the Pi 4B already owned? | **Answered 2026-10-21: yes, owned** → BOM item 17 ₱0 |
| Q-16 | TF dataset: image source/camera, label definition (storage days, sensory, TVB-N), size, species | Needed for baseline and labels |
| Q-17 | Which species is validated first? | Needed for first profile |
| Q-18 | Which Arduino model (spare)? | Not used in design |
| Q-19 | Are scrap board and opaque dark cloth on hand for the camera hood? | **Answered 2026-10-21: yes** → hood from reused materials, ₱0 |
