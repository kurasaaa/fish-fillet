# RoboSort: Fish Fillet QC Line V2

A conveyor line that inspects one fish fillet at a time and sorts it into one of three bins: **FRESH**, **SPOILED** or **REVIEW**. A **camera + CNN** station and a **VOC gas** station (MQ-137 + TGS2603) each produce evidence. A written fusion policy combines the evidence, and a servo swivel chute drops the fillet into a bin. Uncertain, incomplete or faulty inspections never go to FRESH.

The Python package is `fishline/`. The controller is a Raspberry Pi 4B with two Arduino nodes.

> **Status: `SOFTWARE_TESTED` + `SIMULATED`. Nothing is `HARDWARE_VERIFIED`.** No real fillet has run through the V2 machine. Pins, relay polarities, servo angles and VOC thresholds marked `UNCONF` / `PROV` in the config must be confirmed on the bench before fish is run. See [Testing and Validation](#testing-and-validation) for exactly which numbers are measured and which are simulated.

## About this repository and the hosted dashboard

This repository (`kurasaaa/fish-fillet`) is also the home of the **V1 web dashboard**:

* The **root `index.html`** is the V1 static page served by GitHub Pages at <https://kurasaaa.github.io/fish-fillet/>. It reads live data from HiveMQ Cloud. It is left unchanged so the live site keeps working. It is not part of the V2 software.
* The **V2 dashboard** is `fishline/dashboard/index.html`, served by the Pi itself (`fishline/dashboard/server.py`, port 8080). V2 does not depend on the hosted page. An optional read-only cloud view is described in the dashboard source (`?cloud=<host>`).

## Engineering Background

V1 was a first prototype (Pi + 2 Arduinos, DC motor, five MQ sensors, reversing belt to sort). V2 is an upgrade of that line. The V1 audit ([docs/V1_AUDIT.md](docs/V1_AUDIT.md)) found problems that V2 addresses, among them:

* A dead or missing gas sensor could let spoiled fish pass (B1/B2).
* The CNN confidence check could never trigger, and the CNN had no "not a fillet" class (B3, B18).
* A defect-scan error passed the fillet (B4), and sorting reversed the whole belt (B5).
* No cycle IDs, unchecked motor commands, and constants duplicated across files.

The V2 design choices (details in [docs/V2_ENGINEERING_REPORT.md](docs/V2_ENGINEERING_REPORT.md)):

* Fail closed: missing, invalid or uncertain evidence goes to REVIEW, never FRESH.
* One TOML config file is the single source of truth; the Arduino headers are generated from it and hash-checked.
* A tick-driven state machine, a checksummed serial protocol with watchdogs, and a fault catalogue where each fault names the component, symptom and checks.
* VOC readings are raw voltages plus validity checks. No ppm is reported, because no defensible calibration exists yet.

## Components and Hardware

All items are from the project documents. Specifications not listed there are not given here.

| Part | Purpose | Specs / notes from the files |
|---|---|---|
| Raspberry Pi 4B | State machine, camera, CNN, decision, logs, dashboard | 3.3 V GPIO; official 5.1 V 3 A supply |
| Arduino Uno R3 ("motor node") | Belt stepper driver signals, light relay, chute servo | 5 V logic; talks to the Pi over USB serial |
| Arduino-compatible, CH340 ("sensor node") | MQ-137 and TGS2603 analog reads, VOC fan relay | 5 V logic; 64-read average per sample |
| Autonics A6K-G264 stepper + step/direction driver | Belt drive | 2-phase, 56 mm, 1.8 deg, 0.57 N.m, 2.0 A/phase. Driver model unconfirmed (probably MD2U-MD20). Run current limited to 1.0 A/phase in firmware use, belt rate 400 Hz |
| Hobby servo + 3-outlet swivel chute | Sorts into FRESH / REVIEW / SPOILED | Servo model unconfirmed. Own 5-6 V supply, GND joined to the Uno. Open loop (no position sensor) |
| UGREEN USB webcam **or** Pi Camera Module 3 NoIR | Fillet image for the CNN | Selected by `camera.backend`; 640x480 default |
| Relay-switched inspection light | Lighting at the camera station | Active-HIGH relay (per config) |
| Relay-switched fan | VOC purge | Polarity unconfirmed (config assumes active-LOW) |
| MQ-137 | Ammonia-type VOC sensor | Module load resistor measured 1.02 kOhm (config) |
| TGS2603 | VOC sensor | Bare sensor or module not confirmed; RL 10 kOhm marked unconfirmed |
| BME680 (I2C) | Temperature and humidity | Gas heater unused; config uses address 0x77 |
| IR obstacle modules (FC-51 style) x3 | Fillet presence at ENTRY, CAMERA and VOC stations | Reflective; powered from Pi 3.3 V so OUT stays <= 3.3 V |
| E-STOP status contact | Tells the Pi the line is stopped | **A hardware E-STOP that cuts motor and servo power is required and not yet built** |
| 24 V 3 A supply + 3 buck converters | Power | Plan in [docs/WIRING_AND_POWER.md](docs/WIRING_AND_POWER.md); design only |

The bill of materials and component rationale are in [docs/BILL_OF_MATERIALS.md](docs/BILL_OF_MATERIALS.md) and [docs/COMPONENT_SELECTION.md](docs/COMPONENT_SELECTION.md). Those two, and parts of `docs/SYSTEM_ARCHITECTURE.md` and `docs/MECHANICAL_DESIGN.md`, were written for an earlier ESP32-based plan and are marked partly superseded in their headers. The Pi + 2 Arduino design in this README is the current one. CAD for the camera hood, VOC tunnel and chute is in `cad/`.

## Software and Technologies

| Area | Technology |
|---|---|
| Pi software | Python 3.11+ (`tomllib`), pyserial, numpy, OpenCV |
| CNN | Ultralytics YOLO11n-cls (PyTorch `.pt`, NCNN export for the Pi); V1 Keras MobileNetV2 kept as a baseline |
| Firmware | Arduino C++ (`.ino`), Servo library, built with `arduino-cli` for `arduino:avr:uno` |
| Pi I/O | RPi.GPIO, smbus2, bme680, picamera2 (CSI camera only) |
| Dashboard | Python stdlib HTTP server + single-page HTML/JS |
| Records | JSONL event log, SQLite per-fillet records, CSV export |
| Cloud (optional) | paho-mqtt to HiveMQ Cloud, outgoing status only |
| Tests | pytest |
| CAD | FreeCAD (`.FCStd`), STEP and STL exports, Python generators |

## System Architecture

```mermaid
flowchart LR
  subgraph Pi["Raspberry Pi 4B (fishline/)"]
    SM[State machine]
    VIS[Vision worker: camera + CNN + defect scan]
    FUS[Fusion policy]
    DASH[Dashboard :8080]
    LOG[(JSONL + SQLite)]
  end
  CAM[USB webcam / Pi Cam 3 NoIR] --> VIS
  IR[3 IR beams + E-STOP status + BME680] --> SM
  SM <-->|USB serial, protocol v2| MN[Motor node: Uno R3]
  SM <-->|USB serial, protocol v2| SN[Sensor node: CH340 Arduino]
  MN --> STEP[Stepper driver + belt]
  MN --> SERVO[Chute servo]
  MN --> LIGHT[Light relay]
  SN --> GAS[MQ-137 + TGS2603]
  SN --> FAN[Fan relay]
  VIS --> FUS
  SN --> FUS
  FUS --> SM
  SM --> LOG
  SM --> DASH
  SM -.status only.-> CLOUD[HiveMQ Cloud]
```

Belt order: load (ENTRY IR) -> camera station -> VOC station -> chute -> bins. The belt only runs forward. One fillet is in the system at a time.

## Working Principle

1. A fillet is placed at the ENTRY IR. After a debounce and a safety hold (`entry_hold_s`), a new cycle ID is created.
2. The belt moves the fillet to the CAMERA IR, then runs `camera_centering_s` so it stops under the camera.
3. The inspection light turns on; after `settle_s` an image is captured and checked for brightness and sharpness.
4. The CNN classifies the image as `fresh`, `no_fish` or `spoiled`. A defect scan looks for dark spots (bruises).
5. The belt moves the fillet to the VOC IR and `voc_centering_s` further.
6. The fan pre-purges, the sensors stabilise, then 10 samples are taken from each gas sensor, followed by a post-purge.
7. VOC readings are validated (open, short, stuck, ADC error). Features are computed.
8. The fusion policy turns CNN, defect scan and VOC into FRESH, SPOILED or REVIEW.
9. The chute servo moves to the matching angle and waits its travel time; the belt runs `discharge_s` to drop the fillet.
10. The sort is logged as `COMMAND_SENT_UNVERIFIED` (no position sensor), the chute returns home, and the cycle record is written.

The state sequence is: BOOT, SELF_TEST, IDLE_READY, FILLET_DETECTED, MOVE_TO_CAMERA, CAMERA_LIGHT_ON, CAMERA_SETTLE, CAPTURE_IMAGE, CNN_INFERENCE, CAMERA_RESULT_VALIDATION, MOVE_TO_VOC, VOC_PRE_PURGE, VOC_SENSOR_STABILIZE, VOC_SAMPLE, VOC_POST_PURGE, VOC_RESULT_VALIDATION, DECISION_FUSION, MOVE_TO_SORT_POSITION, SORT_DISCHARGE, VERIFY_SORT, RETURN_TO_HOME, CYCLE_COMPLETE, plus FAULT and EMERGENCY_STOP from any state. A bad CNN or VOC *result* is not a machine fault: the fillet completes the cycle and goes to REVIEW. See [docs/STATE_MACHINE.md](docs/STATE_MACHINE.md).

## Circuit Connections and Pin Configuration

From `config/machine_config.example.toml` (BCM numbering on the Pi). `UNCONF` means not yet confirmed on hardware.

**Raspberry Pi**

| Signal | Pin | Notes |
|---|---|---|
| ENTRY IR | BCM 17 | Active LOW (FC-51 style), pull-up |
| CAMERA IR | BCM 27 | same |
| VOC IR | BCM 22 | same |
| E-STOP status | BCM 23 | Pull-up; NC contact, open = pressed (a broken wire stops the line) |
| BME680 | I2C1 (SDA 2, SCL 3) | Address 0x77 (some boards 0x76) |
| Chute servo (alternative) | BCM 18 | Not in use; default is the motor node |
| Node serial ports | USB | `nodes.motor.port`, `nodes.sensor.port` (by-id paths), 115200 baud |

**Motor node (Arduino Uno R3)**

| Signal | Pin | Notes |
|---|---|---|
| Stepper step pulses (CW input, 1-pulse mode) | D8 | UNCONF |
| Stepper direction (CCW input) | D7 | UNCONF; `fwd_dir_high = false` |
| Stepper HOLD OFF | D5 | UNCONF; high releases the motor |
| Chute servo signal | D9 | Servo + on its own supply, GND joined to the Uno |
| Light relay | D6 | Active-HIGH |
| E-STOP sense | not fitted | optional D11 |

**Sensor node (CH340 Arduino)**

| Signal | Pin | Notes |
|---|---|---|
| MQ-137 analog out | A0 | |
| TGS2603 analog out | A1 | UNCONF circuit and RL |
| Fan relay | D7 | Active-LOW, UNCONF |

**Chute angles** (config, degrees): FRESH 90 (home), REVIEW 120, SPOILED 60, `travel_ms = 1500` (provisional). Full I/O map: [docs/HARDWARE_IO_MAP.md](docs/HARDWARE_IO_MAP.md). Wiring and power: [docs/WIRING_AND_POWER.md](docs/WIRING_AND_POWER.md) and [docs/wiring_diagram.png](docs/wiring_diagram.png) (design only, not built).

## Control Logic and Algorithms

**Fusion policy** (`fishline/fusion.py`, outcomes map 1:1 to chute outlets):

| Condition | Outcome |
|---|---|
| CNN result missing/invalid, camera differs from the training camera, or confidence below 0.80 | REVIEW |
| CNN says `no_fish` | REVIEW |
| VOC mode is not `disabled` but the VOC station data is invalid | REVIEW |
| CNN `spoiled` | SPOILED (if VOC is `required` and says fresh: REVIEW) |
| CNN `fresh` and VOC says spoiled | REVIEW (`fusion.disagreement`) |
| CNN `fresh`, defect scan flags a spot | REVIEW (`fusion.anomaly_flag`) |
| CNN `fresh`, defect scan unavailable | REVIEW |
| CNN `fresh`, VOC not contradicting, defect scan clean | FRESH |

`fusion.voc_mode` is `advisory` by default: VOC can veto FRESH but cannot confirm it, until thresholds are measured.

**VOC evaluation** (`fishline/voc.py`): the firmware sends raw millivolts. Per sensor:

```python
rs_kohm = rl_kohm * (vc - v) / v        # vc = 5.0 V supply across RL + Rs
# invalid if min V < 0.05 (open) or max V > 4.90 (short/saturated),
# or std-dev < 0.0001 V (stuck), or an ADC read error occurs
# ratio = Rs / R0 only when r0_kohm is calibrated; verdict only from configured limits
```

A reading is valid only if at least `min_valid_sensors = 2` sensors are valid and all `sample_count = 10` samples arrived. Provisional timing: warm-up 30 min, pre-purge 5 s, stabilise 3 s, sample interval 500 ms, post-purge 10 s.

**CNN image checks:** mean brightness must be 30-225 and Laplacian-variance sharpness at least 20 (provisional). Labels are defined once in the config (`fresh`, `no_fish`, `spoiled`).

**Serial protocol v2** (`fishline/protocol.py`): frames `$<seq>,<TYPE>[,args]*<XX>\n`, where XX is the XOR checksum. Sequence numbers, ACK/NAK, retries (2), duplicate suppression, a 250 ms heartbeat, and node-side stop if no valid frame for 1000 ms. The Pi refuses motion if a node's firmware config hash differs (`CFG-002`).

**Chute interlock:** both the node and the Pi refuse to run the belt until a chute move has had its travel time.

## Installation and Setup

Raspberry Pi OS Bookworm, Python 3.11:

```bash
sudo apt install python3-opencv python3-picamera2 python3-rpi.gpio python3-lgpio python3-smbus2 python3-serial
pip install bme680
python3 -m venv --system-site-packages venv && . venv/bin/activate
pip install -r requirements.txt
sudo usermod -aG video,dialout,i2c $USER    # then log out and in
cp config/machine_config.example.toml config/machine_config.toml
```

Edit `config/machine_config.toml` (ports, pins, polarities, camera, angles), then:

```bash
python -m fishline check-config                 # every problem is named by key
python tools/gen_firmware_config.py             # writes firmware/*/config_generated.h
arduino-cli compile --fqbn arduino:avr:uno firmware/motor_node
arduino-cli upload  --fqbn arduino:avr:uno -p /dev/ttyACM0 firmware/motor_node
# repeat for firmware/sensor_node (needs the "Adafruit ADS1X15" library)
python -m fishline run                          # dashboard at http://<pi>:8080/
```

Prebuilt hex files are in `firmware/hex/` (they must match your config hash).

**Optional cloud status:** set `FISHLINE_HIVEMQ_USERNAME` and `FISHLINE_HIVEMQ_PASSWORD` in the environment and set `cloud.host` in the config. Without them nothing is published and the line is unaffected. No credentials are stored in this repo.

**Not included (too large or local-only):** the V1 Keras model `models/final_model.keras` (22 MB), the trout photo dataset used for training (about 21 GB), and conveyor camera captures. `tools/train_freshness_yolo.py` rebuilds the classifier from the dataset (it contains an absolute path to the author's V1 SD-card recovery folder, which must be edited). The dataset source is _not documented in the project files_.

The operator Settings tab on the dashboard changes timing, sample counts, confidence and policy. Pins, polarities and angles can only be changed in the TOML file followed by a reflash.

## Testing and Validation

The project's own status document separates real from simulated results. That distinction is kept here. **As of the 2026-11-06 status note, nothing had been tested on the physical machine.**

| Result | Label | Detail |
|---|---|---|
| CNN accuracy on held-out trout photos | **MEASURED** on real images (not on the conveyor) | See below |
| CNN on fillet-on-belt composites | **SYNTHETIC** | Real fillet photos pasted on real belt frames |
| Pytest suite, 49 scenarios plus unit tests | **SIMULATED** hardware, software tested | Simulator speaks the real serial protocol |
| Arduino sketch builds | Compile only | Both sketches built for Uno with `--warnings all`, no warnings (2026-10-30 run recorded in docs) |
| Fillet mass estimation (`docs/mass_sim/`) | **SIMULATED** | Assumed fish sizes and yield; not data, never quote as findings |
| Belt, chute, VOC, relays, E-STOP, IR sensors | **NO DATA / DESIGN ONLY** | Bench tests listed in [docs/TEST_AND_SIMULATION_PLAN.md](docs/TEST_AND_SIMULATION_PLAN.md) section 6 are pending |
| VOC thresholds, R0, centering times, chute travel | **PROVISIONAL** | Must be set on the bench |

**CNN (measured, YOLO11n-cls, trained on rainbow trout; [docs/CNN_TRAINING_REPORT.md](docs/CNN_TRAINING_REPORT.md)).** Days 1-3 labelled fresh, days 6-7 spoiled (labels from per-day TVC), split by fillet (41 train / 9 validation / 12 test). The honest estimate is the unseen-fillet **and** unseen-day row:

| Test | YOLO11n-cls | V1 MobileNetV2 |
|---|---|---|
| Unseen fillets, original photos | 114/118 = 96.6 % | 101/118 = 85.6 % |
| Unseen fillets and unseen days, original photos | **81/94 = 86.2 %** | 78/94 = 83.0 % |
| No fillet present | 67/68 = 98.5 % | 0/68 |

Limits stated in the report: no real conveyor-camera fillet images exist; trout only (not validated for tilapia); DSLR photos on a white board, so colour differs from the webcam; the Pi 4B inference time has not been measured; confidence intervals understate the true uncertainty because the test images come from 12 fillets.

**Run the software tests (no hardware):**

```bash
python -m pytest -q                         # 127 tests
python -m fishline sim --list               # scenario table
python -m fishline sim N02 F07 F24          # run chosen scenarios
python -m fishline sim --dashboard          # simulated line at http://127.0.0.1:8080/
```

Result of the last run when this README was written: **127 passed** in 79 s on the development PC (simulated hardware). Earlier documents quote 89 and 105 tests; the suite has grown since.

## Limitations and Future Improvements

* The V2 machine has not run a real fillet. All hardware items above are unverified.
* A hardware E-STOP that cuts motor and servo power is not built; it must be proven on the bench with software commanding motion.
* The CNN is trained on trout photos only and is not validated for tilapia, on the conveyor camera, or on the NoIR camera. Next step in the report: photograph 30+ real fillets on the belt, fresh and spoiled with an independent label, and retest.
* VOC has no validated thresholds. Collect labelled fresh/spoiled data per species, calibrate R0, then consider `voc_mode = "required"`.
* Chute, light and fan are open loop (command sent, not verified). An exit IR sensor would let discharge be confirmed.
* The dashboard has no login: trusted LAN only.
* The HiveMQ credential used by V1 was exposed in the public V1 page and must be rotated.
* Stepper driver model, relay polarity, TGS2603 circuit and servo model are still to be confirmed ([docs/HARDWARE_IO_MAP.md](docs/HARDWARE_IO_MAP.md) section 5).
* YOLO (Ultralytics) is AGPL-3.0; closed commercial use would need a licence.

## Repository Structure

```
index.html                  V1 hosted dashboard (GitHub Pages), unchanged
config/machine_config.example.toml   pins, timings, thresholds, model, policy
fishline/                   Pi software
  machine.py fusion.py voc.py config.py faults.py events.py protocol.py cloud.py bench.py
  hw/        serial link, Pi GPIO, BME680
  vision/    camera + CNN + defect scan worker
  dashboard/ V2 operator web page + HTTP server
  sim/       hardware simulator + scenarios
firmware/    motor_node, sensor_node sketches, common protocol header, prebuilt hex
tools/       gen_firmware_config.py, train_freshness_yolo.py, no_fish_captures.txt
models/      YOLO11n-cls weights + NCNN exports
tests/       unit, scenario, E-STOP, long-run, dashboard and vision tests
cad/         FreeCAD parts, STEP/STL exports, drawings (PDF/PNG), generators
docs/        design, I/O map, state machine, faults, config reference, test plan, reports
renders/animation/  animation generator script and notes (shows an older design)
requirements.txt  pytest.ini
```
