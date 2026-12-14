# Test and Simulation Plan — V2

Result levels: `SIMULATED` → `SOFTWARE_TESTED` → `HARDWARE_VERIFIED`. A passing simulation proves the logic, not the wiring. Rows in §2–§4 are **SIMULATED / SOFTWARE_TESTED: passing** (results in §7). §6 bench tests are **PENDING**.

## 1. How the simulator works

`fishline/sim/` implements the same interfaces as `fishline/hw/`: MotorNode, SensorNode, Camera, Classifier, Gpio and Clock. The simulated belt moves a fillet's position at a configured speed, and the IR sensors trip from that position. The simulated chute moves over a configured time; the machine is only told the travel time passed. Simulated MQ-137 and TGS2603 return voltages from a script. Time is virtual, so a 3-minute cycle runs in milliseconds. Faults are injected by name in each scenario file (`sim/scenarios/*.toml`). Each run produces the same JSONL events and SQLite records as the real machine. Every test checks: the fault code, the component named, the safe outputs, no motion after a fault, never FRESH from missing data, no mix-up of cycle IDs, and the reset rules.

## 2. Normal scenarios (CLAUDE (1).md §14.1)

| ID | Scenario | Expected |
|---|---|---|
| N01 | start-up, self-test ok | IDLE_READY, chute REVIEW, all outputs safe |
| N02 | CNN fresh + VOC fresh + anomaly clean | FRESH bin |
| N03 | CNN spoiled + VOC spoiled | SPOILED bin |
| N04 | CNN fresh / VOC spoiled | REVIEW (`disagreement=review`) / SPOILED (`=spoiled`) |
| N05 | CNN spoiled / VOC fresh | same as N04 |
| N06 | CNN confidence < τ | REVIEW, CNN-004 |
| N07 | VOC complete, both sensors valid | features logged, sample count = N |
| N08 | one sensor invalid, `min_valid_sensors=1` | continue + VOC-001; with `=2` → REVIEW |
| N09 | sort command finished | chute `COMMAND_SENT_UNVERIFIED`; discharge `UNVERIFIED` without exit IR |
| N10 | 5 fillets one after another | 5 distinct IDs, each image/sample/record matched to its own ID |
| N11 | `voc_mode=advisory`, no thresholds set | the VOC verdict is "none". Decision on CNN + anomaly; the reason says the VOC was advisory |
| N12 | camera backend ≠ model camera | REVIEW + CNN-005 unless allowed |

## 3. Injected faults (§14.2)

| ID | Injection | Expected code → outcome |
|---|---|---|
| F01 | camera missing at start-up | CAM-001, start-up blocked |
| F02 | capture timeout | CAM-002 → REVIEW |
| F03 | blank / dark / overexposed frame | CAM-003 → REVIEW |
| F04 | model file missing | CNN-001, start-up blocked |
| F05 | inference exception / timeout | CNN-002 / CNN-003 → REVIEW |
| F06 | unknown label index | CNN-004 → REVIEW |
| F07 | MQ-137 open (≈0 V) | VOC-001 names MQ-137; **never FRESH** if VOC is required |
| F08 | TGS2603 open | VOC-001 names TGS2603 |
| F09 | sensor stuck | VOC-002 |
| F10 | sensor saturated | VOC-001 (short/saturated) |
| F11 | BME680 fails / stale | ENV-001, cycle continues, context marked missing |
| F12 | fan ACK missing | FAN-002 → FAULT |
| F13 | relay polarity undeclared / duplicate pin | CFG-001 / REL-001 at start-up |
| F14 | motor node absent | COM-001 |
| F15 | belt jam (IR never reached) | MOT-001, belt stopped, cycle FAILED |
| F16 | servo dead (undetectable without feedback) | no fault; FRESH decision lands in REVIEW |
| F18 | heartbeat lost | the node stops by itself, COM-005 |
| F19 | duplicate / out-of-order / foreign-cycle frames | COM-004, ignored, no repeated action |
| F20 | node reboots mid-cycle | COM-003, cycle FAILED, manual clear |
| F21 | invalid config value | CFG-001 names the key |
| F22 | brownout of the Pi, restart | boots safe, the open record is marked INTERRUPTED |
| F23 | second fillet put on during transfer | TRK-001 |
| F24 | E-STOP during sorting | reset refused until the belt is cleared |
| F25 | dashboard sends BELT/reset in the wrong state, or while E-STOP is active | OPS-001, refused |
| F26 | E-STOP pressed mid-cycle | ESTOP-001, reset refused until it is released |

## 4. Unit tests

config validation (each rule in CONFIGURATION_REFERENCE §3) · protocol framing/checksum/seq · VOC validity checks and features · CNN output validation and the confidence threshold · fusion truth table (all input combinations) · state transitions and timeouts · fault catalogue completeness (every code used has an entry) · actuator interlocks (no belt while the chute is unconfirmed; no chute while the belt runs) · dashboard API mapping and command refusals.

## 5. Builds and checks that will be run

`pytest` (unit + scenarios) · `arduino-cli compile` for both nodes, if arduino-cli is installed (it is not yet — install, or report the build as not run) · a Python lint/compile check · the dashboard served by the simulator and loaded in a browser.

## 6. Bench tests (hardware — PENDING, done by the user)

1. Each IR sensor: `ir_check` equivalent; check the output voltage is ≤ 3.3 V at the Pi pin.
2. Belt direction and duty with the belt unloaded; then the centering times with a real fillet.
3. Chute: set the angles; watch each position by eye; time the moves and set `chute.travel_ms`; check the servo current at stall against the supply.
4. Relays: polarity; the light and fan actually switch.
5. E-STOP: pressing it removes motor and servo power **with the software running a belt command** (meter on the stepper driver supply, not the L298N supply).
6. VOC: warm-up drift curve; clean-air baseline repeatability; then the fresh/spoiled data collection described in `CNN_AND_VOC_FUSION.md`.
7. CNN: run the saved V1 captures through V2 and compare against the V1 annotated labels (same model, same preprocessing → identical classes are expected).

## 7. Results (2026-10-30, Windows 11 development PC, Python 3.11.9, pytest 9.1.1)

| Command | Result |
|---|---|
| `python -m pytest -q` (after the review fixes) | **89 passed**: 49 scenarios (`tests/test_scenarios.py`), 32 unit tests (`tests/test_units.py`), 4 anomaly tests, 4 vision/dashboard tests |
| `python -m fishline check-config` | example config valid; firmware hashes motor `95053f03`, sensor `f1697b3e` |
| `arduino-cli compile --fqbn arduino:avr:uno --warnings all` (arduino-cli 1.5.2-rc.1, arduino:avr 1.8.8, Servo, Adafruit ADS1X15 2.6.2), after the review fixes | motor_node: 8 940 B flash (27 %), 933 B RAM (45 %), no warnings · sensor_node: 11 588 B (35 %), 992 B RAM (48 %), no warnings |
| Real model through V2 `Classifier` vs the V1 path on the 64 V1 captures | identical classes, max Δp 5×10⁻⁵ (see V1_AUDIT §11) |
| Vision worker subprocess with no camera present | reports `CAM-001`, never "ready" |
| Dashboard `render()` run in Node on real snapshots (normal, jam, E-STOP, camera-domain cases) | no exceptions; every element ID used exists |
| `python -m fishline sim --dashboard` + HTTP smoke (`/api/stream`, `/api/state`) | live snapshots streamed; cycles completed |

Scenario IDs that differ from §2/§3: F05b (late inference result discarded in the next cycle), F13b (duplicate pin), F21b (firmware config-hash mismatch), F23b (second fillet while the belt runs), F27 (recovery after a jam), N04b, N08b, N13 (bruise → REVIEW), N14 (VOC centering overshoot → VOC invalid), N15 (camera centering overshoot → CNN invalid), F28 (VOC sampling stalls → REVIEW), F29 (chute switch breaks during discharge → node stops belt). F22 (brownout) is tested as `test_interrupted_cycle_survives_restart`.

**Not executed:** anything on the real Pi, Arduinos, camera, sensors, relays, servo or E-STOP. The C framing code was compiled but has not been run against the Python side (no host C compiler and no boards). The first bench session should run `python -m fishline run` against the flashed nodes and confirm the handshake.
