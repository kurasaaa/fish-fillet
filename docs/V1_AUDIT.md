# V1 Audit — fish-fillet-qc-line (predecessor)

Audit date: 2026-10-30. Required as Phase A by `CLAUDE (1).md`.
Source inspected (read-only, nothing modified):
`C:\Users\victo\OneDrive\Documents\PROJECT FISH FILLET\SD_RECOVERY_2026-10-17\home\kurasa\Project_Fillet\fish-fillet-qc-line`

Status labels used: **CODE** = read in source; **CONFIG** = read in the deployed `.env`;
**DOC** = stated only in V1 docs; **UNCONFIRMED** = needs hardware check.
Nothing in this report is `HARDWARE_VERIFIED`.

---

## 1. Repository map

| Path | Runs on | What it does |
|---|---|---|
| `raspberry_pi/orchestrator.py` (1229 lines) | Raspberry Pi | The whole machine: GPIO IR checkpoints, E-STOP tap, both serial links, CNN worker supervision, anomaly scan, VOC verdict, reject-by-reversal, MQTT publish. Owns the sequence. |
| `raspberry_pi/cnn_worker.py` | Pi (subprocess) | USB webcam discovery/capture, Keras inference, saves raw + annotated JPEGs. JSON over stdin/stdout. |
| `raspberry_pi/anomaly_detector.py` | Pi (in-process) | Dark-spot/bruise scan inside the fillet mask (already ported to V2 as `software/vision/anomaly_detector.py`). |
| `raspberry_pi/sht20_pi.py` | Pi | SHT20 temp/RH over Pi I2C bus 1, CRC-checked, returns `(None, None)` on failure. |
| `raspberry_pi/models/` | Pi | `final_model.keras` (wired), `best_model.keras` (unused), `model.tflite` (unused). |
| `raspberry_pi/class_names.txt` | — | `fresh`, `spoiled` — not read by the production path. |
| `raspberry_pi/{cycle,voc,camera_ml,motor,mqtt}_test.py`, `ir_check.py` | Pi | Bench test scripts. Each copies constants from the orchestrator instead of sharing them. |
| `raspberry_pi/apply_*.py` | Pi | One-shot text patchers that edited `orchestrator.py` in place. Already applied. |
| `raspberry_pi/*.bak*` | — | 9 backup copies of orchestrator/cnn_worker/etc. Dead weight. |
| `raspberry_pi/captures/` | — | 61 raw + annotated + anomaly images, 2026-09-24 … 2026-10-11, filenames are timestamps only. |
| `arduino/motor_arduino/MotorArduino.ino` | Arduino #1 | `RUN:FWD` / `RUN:REV` / `STOP` for an **L298N + DC gear motor**, 30 s serial watchdog. V1 docs say it was *written from scratch without seeing the hardware*. |
| `arduino/sensor_arduino/SensorArduino.ino` | Arduino #2 | MQ-3/9/5/135 on A0–A3, MQ-137 via ADS1115 ch0, SHT20 on I2C, R0 calibration, `DATA,…` lines. |
| `dashboard/index.html` | Browser | Static page, subscribes to HiveMQ Cloud `fishline/state`. Read-only display. |
| `docs/` | — | ARCHITECTURE, SERIAL_PROTOCOL, MQTT_SCHEMA, BUGS_AND_FIXES. |

## 2. Actual data flow (from code)

```
ENTRY IR (GPIO17) ──debounce 50 ms──► 5 s safety hold ──► RUN:FWD ──► motor Arduino
CNN IR (GPIO27) ──► run 0.7 s more (centering) ──► STOP ──► sleep 2.0 s
   └► cnn_worker: flush 5 frames → JPEG → re-read → resize 224² (squash) → MobileNetV2 → softmax[2]
   └► if fresh: anomaly_detector on the same JPEG
   └► if CNN fail ──► reject_cycle(): RUN:REV until ENTRY IR, +5 s, STOP   ◄── sorting = belt reversal
VOC IR (GPIO22) ──► run 1.5 s more ──► STOP ──► 5 × (READ → DATA line, 1 s apart)
   └► any sample over NH3 25 / CO2 800 / alcohol 15 "ppm" ──► reject_cycle()
PASS ──► RUN:FWD 2.0 s (timed, no exit sensor) ──► STOP ──► count "good"
every state change ──► whole state dict ──► MQTT (retain, QoS 0) ──► dashboard
```

Device responsibilities: **Pi** owns the state machine, vision, decisions, GPIO; **motor Arduino** is a dumb H-bridge relay of serial commands; **sensor Arduino** owns MQ warm-up/calibration/conversion to "ppm".

## 3. Physical I/O as found

| Signal | Device / pin | Polarity | Source | Status |
|---|---|---|---|---|
| ENTRY_IR | Pi BCM17, pull-up | active-LOW | CODE | sensor model UNCONFIRMED |
| CNN_CHECKPOINT_IR | Pi BCM27, pull-up | active-LOW | CODE | UNCONFIRMED |
| VOC_CHECKPOINT_IR | Pi BCM22, pull-up | active-LOW | CODE | UNCONFIRMED |
| ESTOP_TAP | Pi BCM23, pull-up | HIGH = stopped (open wire reads stopped — fail-safe) | CODE | `ir_check.py` says "not wired yet"; real power-cut circuit UNCONFIRMED |
| SHT20 | Pi I2C1 (GPIO2/3), 0x40, 3.3 V | — | CODE | |
| Motor ENA / IN1 / IN2 | Arduino D9 / D8 / D7 | — | CODE, **assumed by V1 author** | UNCONFIRMED; conflicts with "stepper" (see §6) |
| MQ-3 / MQ-9 / MQ-5 / MQ-135 | Sensor Arduino A0 / A1 / A2 / A3 | analog 0–5 V | CODE | RL = 10 kΩ assumed, UNCONFIRMED |
| MQ-137 | ADS1115 (0x48) ch0, gain ±6.144 V | analog | CODE | ADS1115 VDD UNCONFIRMED |
| Motor Arduino serial | `/dev/serial/by-id/usb-Arduino…0043…` (genuine Uno R3) | 115200 | CONFIG | `motor_test.py` hard-codes a **different** port (`FIREPHX FX2348N`) |
| Sensor Arduino serial | `/dev/serial/by-id/usb-1a86_USB_Serial…` (CH340 clone) | 115200 | CONFIG | |
| Camera | `/dev/v4l/by-id/usb-UGREEN_Camera…` USB webcam, 640×480, continuous AF, auto exposure | — | CONFIG | |
| Inspection light | **none in code** | — | — | missing |
| VOC fan | **none in code** | — | — | missing |
| Sorting separator / servo | **none in code** | — | — | missing |
| Exit / bin confirmation | **none** — accept uses a timed 2 s run | — | — | missing |

## 4. What works and is worth keeping

- `cnn_worker.py` camera discovery: skips Pi ISP/codec nodes, tries MJPG→YUYV, verifies real frames, auto-reopens on USB drop, clear permission errors. Keep.
- CNN worker isolated as a subprocess with startup timeout, stderr drain (fixed a real 64 KB pipe deadlock), bounded restarts. Keep the pattern.
- `sht20_pi.py`: CRC-checked, returns `None` rather than inventing a value. Keep.
- Motor-side 30 s serial watchdog; E-STOP tap wired fail-safe (open = stopped); entry re-arm guard against re-inspecting a parked fillet; checkpoint travel timeouts; `HALTED` distinct from `RUNNING`. Keep the ideas.
- `anomaly_detector.py` already ported (V2 decision D-25).
- Model: `final_model.keras` = MobileNetV2 (ImageNet), input 224×224×3, preprocessing inside the model (`Lambda mobilenet_preprocess`, raw 0–255 RGB in), head GAP → Dropout 0.3 → Dense 64 relu → Dropout 0.2 → Dense 2 softmax. Saved with Keras 3.15.1 on 2026-09-02. Class order `{0: fresh, 1: spoiled}` (from code; training script not in repo → UNCONFIRMED).

## 5. Bugs and likely failure points (ranked)

| # | Severity | Finding | Where | Effect |
|---|---|---|---|---|
| B1 | **CRITICAL** | Disconnected/failed MQ sensor reads as clean air. `readRs()` clamps `vOut` to 0.01 V → Rs huge → Rs/R0 huge → ppm = a·ratio^(negative b) ≈ 0 → under every threshold. | `SensorArduino.ino` readRs / ratioToPpm | A dead sensor makes spoiled fish **PASS**. Violates "no false FRESH from missing data". |
| B2 | **CRITICAL** | NaN and missing values pass the VOC check: `get("nh3_ppm", 0)` defaults to 0, and `NaN > threshold` is `False`. | `orchestrator.py` run_voc_check | Same as B1 for parse/sensor faults. |
| B3 | HIGH | CNN low-confidence check can never fire: 2-class softmax max is always ≥ 0.50, threshold is 0.35. | `CNN_CONF_THRESHOLD = 0.35` | Every prediction is treated as confident; no UNKNOWN path exists. |
| B4 | HIGH | Anomaly scan error → PASS (`ANOMALY_FAIL_OPEN_ON_ERROR = True`). | orchestrator | Scan failure silently passes the fillet. |
| B5 | HIGH | Sorting is by **reversing the belt** back over the loading end into a "reject bin". | `reject_cycle()` | Forbidden by both V2 specs; spoiled fish travels back over the inspection zones and the load point (hygiene, re-detection). No separator exists. |
| B6 | HIGH | `READ` reply is not matched to the request: the event is set by *any* `DATA` line, including the 2 s periodic stream. `latest_sensor_data` is one global dict with no cycle ID or timestamp check. | `request_sensor_reading()` | Readings can be stale or from before the fillet arrived. |
| B7 | HIGH | Sensor calibration result is ignored (`start_sensor_and_wait_for_calibration()` return value discarded); handshake failures only warn and continue. | startup | Machine runs half-initialised; fails later mid-cycle. |
| B8 | HIGH | R0 is "calibrated" on every boot after a 20 s warm-up, in whatever air is present, using datasheet clean-air factors. MQ datasheets specify ≥ 24–48 h preheat. All "ppm" values (and MQ-137's curve, copied from MQ-135) are not defensible concentrations. Thresholds 800/15/25 have no experimental basis. | `SensorArduino.ino`, orchestrator | VOC verdict is not scientifically meaningful as-is. |
| B9 | MEDIUM | No cycle/fillet ID. Images named by timestamp; VOC readings, verdict and counts not linked to an image. | everywhere | No traceability; cannot reproduce a decision. |
| B10 | MEDIUM | Motor commands are fire-and-forget: replies (`OK:`, `WATCHDOG_STOP`) are logged, never checked. Accept path is a timed 2 s run with no exit sensor. | `motor_run()` | A dead motor link looks like normal operation until a checkpoint timeout. |
| B11 | MEDIUM | E-STOP not polled during CNN settle/inference or VOC sampling (blocking `sleep`). Belt is stopped then, so low risk, but status is wrong. | run_cnn_check / sample_voc_readings | |
| B12 | MEDIUM | `HALTED` can only be cleared by restarting the process — no acknowledge/reset path. | main_loop | |
| B13 | MEDIUM | Second fillet placed while a cycle runs is not tracked; a reject reversal would drag it back too. | design | Cycle-ID mix-up risk. |
| B14 | MEDIUM | Class order defined in 3 places (`CNN_CLASS_NAMES`, `CNN_HEALTHY_CLASS_ID`, `class_names.txt`). | | Drift risk. |
| B15 | LOW | Image is written to JPEG and re-read before inference (extra lossy step; must match training pipeline — UNCONFIRMED). Resize squashes aspect ratio. | cnn_worker | Possible train/serve skew. |
| B16 | LOW | Test scripts copy constants (pins, timeouts, thresholds) instead of importing them; `motor_test.py` has a different motor port. | `*_test.py` | Config drift. |
| B17 | LOW | `paho-mqtt<2.0`, `tensorflow` full install on Pi; `.tflite` unused. | requirements | Slow startup (90 s worker timeout in `.env`). |

## 6. Conflicting definitions

| Topic | Source A | Source B |
|---|---|---|
| Conveyor motor | `MotorArduino.ino`: DC gear motor + L298N (author's guess) | `CLAUDE (1).md` §1.2: **stepper motor + driver already owned** |
| Motor port | `.env`: Arduino Uno (0043) | `motor_test.py`: FIREPHX FX2348N |
| SHT20 location | `SensorArduino.ino`: on Arduino I2C | `apply_sht20_pi.py` + orchestrator: on Pi I2C (Arduino sends 0/NaN) |
| Camera | V1 deployed: UGREEN USB webcam | Existing V2 docs / memory: Pi Camera Module 3 NoIR |
| Gas sensors | V1 + dataset: MQ-3, MQ-5, MQ-9, MQ-135, MQ-137 | Existing V2 BOM rev 3: TGS2603 + MQ-137 |
| Controller | V1: Pi + 2 Arduinos | Existing V2 docs: Pi 4B + ESP32 |
| Rejects | V1: belt reversal | Both V2 specs: dedicated separator |
| Governing spec | `CLAUDE.md`: standalone, no reuse of other projects | `CLAUDE (1).md`: V2 *is* an upgrade of V1 |

## 7. Electrical and mechanical risks (none verified)

- **Security:** the dashboard file still contains the HiveMQ username/password in plain text, and the same credential has publish rights. The recovered `.env` holds the live credential. Rotate it; V2 should not ship a broker credential in a static page.
- No light or fan relay exists yet. Relay module model, polarity, contact rating and load supplies: UNCONFIRMED.
- MQ heaters: 5 sensors × ~150 mA (typ. per datasheet heater ~750–900 mW) ≈ 0.75 A at 5 V. This must not come from the Arduino's USB 5 V pin. The actual supply is UNCONFIRMED.
- E-STOP: only a GPIO status tap exists in code. Whether a physical contact really removes motor power is UNCONFIRMED → treat as **safety gap** until verified.
- No exit or bin confirmation sensor, so sorting can never be `VERIFIED` with the current hardware.
- Reject path dumps spoiled fish at the loading end → cross-contamination.
- Common ground between the Pi, two Arduinos, the motor driver and the future servo supply is undocumented.

## 8. Dashboard vs. the real machine

Shows: status pill (RUNNING / HALTED / E-STOPPED), 4 belt zones, accept/reject counts, 7 sensor tiles in "ppm", rolling log.
Missing per the V2 spec: cycle ID, CNN class/confidence/image, anomaly result, fusion reason, VOC sampling progress, per-sensor validity, fault code + component + checks, stale/offline marking (retained MQTT message can show old data as live), timeline, history/CSV, config page, ack/reset. "ppm" labels overstate the calibration (B8).

## 9. Retain / refactor / replace

| Item | Decision |
|---|---|
| `cnn_worker.py` camera layer | **Retain** (move into `vision/capture`) |
| CNN subprocess supervision | **Retain pattern**, add cycle ID + inference timeout as distinct faults |
| `final_model.keras` | **Retain**; consider `.tflite` after an equivalence test on the saved captures |
| `sht20_pi.py` | **Retain** |
| `anomaly_detector.py` | Already ported (fail-closed in V2) |
| `orchestrator.py` monolith | **Replace** with modular state machine + config file + fault catalogue |
| Serial protocol | **Refactor**: add sequence numbers, ACKs, heartbeat, versioned messages; keep line-based ASCII/JSON |
| `SensorArduino.ino` | **Refactor**: send raw ADC/volts + validity flags, not curve "ppm"; non-blocking calibration; detect open/short/saturated/stuck |
| `MotorArduino.ino` | **Replace** to drive the real (stepper) driver once identified |
| Reject-by-reversal | **Replace** with separator (servo or other — pending mechanism) |
| Dashboard | **Refactor** keeping the visual identity; remove embedded credential |
| `apply_*.py`, `*.bak*` | **Drop** (history only) |

## 10. Missing information that blocks V2 hardware decisions

1. Which spec governs this folder (`CLAUDE.md` vs `CLAUDE (1).md`), and whether the existing V2 design (ESP32, TGS2603, Pi NoIR) is superseded.
2. Conveyor motor: stepper model, driver model (A4988 / DRV8825 / TB6600 / …), supply voltage — or is it really the DC motor/L298N in `MotorArduino.ino`?
3. Which controller(s) stay: Pi + Uno + CH340 Nano/Uno, or ESP32?
4. Camera: UGREEN USB webcam or Pi Camera Module 3 NoIR? (The model was trained on images from one of them; using a different camera is a domain shift.)
5. Relay module (channels, active-LOW/HIGH, coil voltage), light type/voltage, fan type/voltage.
6. Servo model, separator geometry, and whether a third reject/review bin is physically possible.
7. Any feedback hardware owned (limit switch, exit IR, encoder)?
8. Is the E-STOP physically wired to cut motor power?
9. Dataset: species, image count per class, split, and the training script/metrics for `final_model.keras`.

## 11. Addendum: evidence from the V1 captures (2026-10-30, run on the development PC)

The V1 model `final_model.keras` was run over the 64 raw images in V1 `captures/raw/`, using V2's `fishline/vision/worker.py`. **The images have no ground-truth labels**, so none of this is a measure of accuracy.

| Check | Result |
|---|---|
| V2 preprocessing vs the V1 `cnn_worker.py` path (same images) | max probability difference 5×10⁻⁵ → V2 reproduces V1 inference |
| Class distribution | **64 / 64 "fresh"**, 2 below 0.80 confidence |
| Non-fish images | a frame showing **only a relay module on the belt** → "fresh"; an empty dark belt → "fresh"; a plain grey frame → "fresh" 0.78 |
| V2 image-validity limits (provisional) | 8 / 64 rejected; the ones inspected were a hand over the lens and an empty belt (correct rejections) |
| Defect-scan segmentation (V1 thresholds, tuned on tray images) | 31 clean, 13 flagged, **20 invalid (could not find the fillet)**; the relay-module image was "flagged", i.e. segmented as a fillet |
| Inference time on the development PC (CPU) | ≈ 139 ms per image; **the Pi 4B time is not measured** |

**B18 (HIGH): the CNN has no "not a fillet" outcome.** It returns "fresh" for images with no fish in them. V1 would then pass such an item if the defect scan said "clean". In V2 the IR sensor confirms only that *an object* is there, not a fillet. V2 limits the damage: invalid images are rejected, an unsegmentable image goes to REVIEW, and a valid VOC station is required even in advisory mode. It cannot fix the model. Recommendation: retrain with an "other/empty" class (or a validated presence check), using images from the V2 camera and lighting. Also check whether the training set really contains spoiled examples that look like these captures.
**B19 (MEDIUM): the defect scan is not validated on this belt.** 31 % of the real captures could not be segmented, and those fillets go to REVIEW in V2. Calibrate the belt background (`calibrate_background`) under the V2 light and re-tune it on labelled images.
