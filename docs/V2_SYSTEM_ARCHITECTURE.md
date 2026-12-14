# Fish Fillet QC Line V2 — System Architecture

Status: **DESIGN (Phase B)**. Nothing here is `HARDWARE_VERIFIED`.
Governing spec: `CLAUDE (1).md`. Baseline: the V1 repo audited in `V1_AUDIT.md`.
User decisions (2026-10-30): keep V1 hardware (Raspberry Pi + 2 Arduinos, Autonics A6K-G264 stepper + step/direction driver, corrected 2026-11-06), with three changes: (1) camera supports **both** the UGREEN USB webcam and the Pi Camera Module 3 NoIR; (2) VOC = **MQ-137 + TGS2603** (MQ-3/5/9/135 removed); (3) a **3-bin separator** (FRESH / SPOILED / REVIEW). No ESP32.

This replaces `SYSTEM_ARCHITECTURE.md` wherever the two conflict (ESP32, NEMA 23 stepper). The mechanical items in `MECHANICAL_DESIGN.md` (swivel chute, camera hood, VOC tunnel) are still valid proposals.

## 1. Block diagram

```
                         ┌─────────────────────────── Raspberry Pi 4B ───────────────────────────┐
  Operator browser ◄─HTTP/SSE (LAN)─┤ dashboard server ◄── cycle records (SQLite) + events (JSONL)  │
  (no cloud/MQTT view in V2)        │        ▲                                                        │
                                    │  ┌─────┴──────── machine controller (state machine) ─────────┐  │
                                    │  │ fault manager · fusion · config/validation · cycle IDs     │  │
                                    │  └──┬──────────┬───────────────┬──────────────┬──────────────┘  │
                                    │  vision      motor link      sensor link     GPIO               │
                                    │  worker      (serial, seq/   (serial, seq/   IR×3 (+exit IR*)   │
                                    │  (subproc)   ACK/heartbeat)  ACK/heartbeat)  E-STOP status      │
                                    │  usb|csi cam      │               │          BME680 (I2C)       │
                                    └──────┬────────────┼───────────────┼──────────────────────────────┘
                                           │ USB        │ USB           │ USB
                  UGREEN webcam ──or── Pi Cam 3 NoIR    ▼               ▼
                                         ┌────────────────────┐ ┌──────────────────────┐
                                         │ MOTOR NODE (Uno R3)│ │ SENSOR NODE (CH340)  │
                                         │ driver → stepper   │ │ MQ-137 (A0)          │
                                         │ servo → swivel     │ │ TGS2603 (A1)         │
                                         │ chute (open loop)  │ │ fan relay            │
                                         │ light relay        │ │ raw ADC + validity   │
                                         │ HB watchdog        │ │ HB watchdog          │
                                         └────────────────────┘ └──────────────────────┘
     Hardware E-STOP: NC contact chain cuts stepper driver supply + servo supply directly (not via software).
     * = UNCONFIRMED hardware, see HARDWARE_IO_MAP.md
```

## 2. Authority

The **Pi owns the machine sequence**. The Arduinos are I/O nodes: they run commands, enforce local interlocks, and report. Neither node advances the sequence on its own. Each node has **local safety authority**: it stops the belt and holds the servo if the Pi heartbeat is lost, and it refuses belt motion while the chute is not at a confirmed position.

| Function | Owner | Why |
|---|---|---|
| State machine, cycle IDs, fusion, faults, logging | Pi | needs camera/CNN results and storage |
| Camera capture, CNN, anomaly scan | Pi (worker subprocess) | V1 pattern works; isolates TF crashes |
| IR checkpoints, E-STOP status, BME680 | Pi GPIO/I2C | IR/E-STOP as V1; BME680 replaces the V1 SHT20 on the same bus |
| Belt step pulses/direction, light relay | Motor node | deterministic timing; heartbeat watchdog |
| Chute servo signal (D9) | Motor node | the Pi sends the angle; node and Pi both enforce the belt/chute interlock |
| MQ-137/TGS2603 ADC, fan relay | Sensor node | as V1; 5 V analog domain stays off the Pi |
| Cutting motor and servo power in an emergency | Hardware E-STOP circuit | software is never the only barrier |

Why a Pi plus two Arduinos rather than one board: see `CONTROLLER_RATIONALE.md`.

The light relay is on the motor node and the fan relay on the sensor node because both nodes have 5 V logic that matches typical 5 V relay modules. Whether the Pi's 3.3 V GPIO can reliably drive the user's relay board is unknown.

## 3. Software modules (as built)

```
config/machine_config.example.toml   single source of truth (copy → machine_config.toml); operator_overrides.json = dashboard subset
fishline/                            Pi package (Python ≥ 3.11, stdlib + pyserial/OpenCV/TensorFlow)
  config.py          load + merge + validate (CFG-001 per key), firmware values + hashes
  machine.py         state machine (tick-driven, injected clock), cycle records, interlocks, commands
  fusion.py          decision policy (pure function)
  voc.py             raw mV → validity (open/short/stuck/ADC error) → features (V, Rs, Rs/R0) → verdict
  faults.py          fault catalogue + manager (latch, acknowledge, reset limit)
  events.py          JSONL events (rotating) + SQLite per-fillet records + CSV export
  protocol.py        frame encode/decode (protocol v2)
  hw/link.py         NodeLink: seq/ACK/retry, heartbeat, status, reboot detection
  hw/real.py         pyserial reader thread, RPi.GPIO inputs, BME680, wall clock
  vision/worker.py   subprocess: camera (usb via V1 discovery code | csi via picamera2), image checks, CNN, defect scan
  vision/client.py   Pi-side worker handle (start, request, poll, bounded restarts)
  vision/anomaly_detector.py   V1 bruise/dark-spot scan (fail-closed port)
  dashboard/         stdlib HTTP server (JSON API + SSE) and single-page operator UI
  sim/               world model, simulated nodes speaking protocol v2, fake vision, scenario table + runner
  __main__.py        check-config | run | sim
firmware/common/fishline_protocol.h  shared framing (copied into each sketch by the generator)
firmware/motor_node/   stepper belt, light relay, HB watchdog, run limits (no servo since fw 3.0.0)
firmware/sensor_node/  analog sampling (raw mV; A0/A1, ADS1115 optional), fan relay, HB watchdog
tools/gen_firmware_config.py         config → config_generated.h + CONFIG_HASH
tests/                               unit, scenario, vision (real model) and dashboard-render tests
```

V1 → V2 mapping: `orchestrator.py` → `machine.py` + `config.py` + `faults.py` + `events.py` + `dashboard/server.py`; `cnn_worker.py` → `vision/worker.py` + `vision/client.py`; `MotorArduino.ino` → `motor_node.ino`; `SensorArduino.ino` → `sensor_node.ino` (curve "ppm" removed); MQTT/HiveMQ publishing → local dashboard (remote MQTT view not implemented in V2).

## 4. Configuration single source of truth

- `config/machine_config.toml` holds everything: pins, polarities, timings, thresholds, model, camera, fusion and faults policy.
- Firmware pins and timings are **generated** from that file into `config_generated.h`, along with a `CONFIG_HASH`. At startup each node reports `HELLO fw=… proto=2 cfg=<hash>`, and the Pi refuses to enable motion if the hash differs (`CFG-002`). So a value is never maintained in two places by hand.
- The dashboard edits only an allow-listed set of operator keys, saved in `operator_overrides.json`. Pins and motion limits are editable only in engineering mode, and changing them requires regenerating the firmware and reflashing.

## 5. Camera: both backends

`camera.backend = "usb" | "csi"`. The CNN config records `model.trained_on_camera`. If the active camera differs from it, every CNN result is tagged `DOMAIN_UNVALIDATED`. The fusion policy then sends the fillet to **REVIEW** unless `fusion.allow_unvalidated_camera = true` is set deliberately, and the dashboard shows a banner while it is set. The NoIR sensor has no IR-cut filter, so colours shift under mixed lighting. A model trained on webcam images is not valid for it until it has been re-validated.

## 6. Sorting: 3-position swivel chute

This is the mechanism from `MECHANICAL_DESIGN.md` §8: a chute under the head pulley rotates about a vertical axis to three positions: **FRESH (home, servo 90°)**, REVIEW (servo 120°), SPOILED (servo 60°). There are no position switches, so the chute position is commanded, not confirmed. The chute only moves when the belt is stopped, and the belt only starts after the chute's travel time has passed. A fillet then gets a timed discharge run (PROVISIONAL). An optional exit IR beam (UNCONFIRMED hardware) would let the system confirm the discharge. Without it, the result is `DISCHARGE_UNVERIFIED`.

Chute servo: driven from the motor node D9 (`CHUTE,<pos>,<angle>`, motor fw 3.1.0). Because FRESH is home, a dead or stuck servo sends every fillet to FRESH without any alarm (no position sensor).

## 7. Communication

ASCII lines at 115200 baud: `$<seq>,<TYPE>[,args…]*<XOR-hex>`. Every command gets an `ACK`/`NAK` with the same seq. The Pi sends a heartbeat `HB` every 250 ms (PROVISIONAL). A node that sees no valid frame for `heartbeat_timeout_ms` (PROVISIONAL 1000 ms) stops the belt, turns relays to their safe state, holds the servo where it is, and reports `HB_LOST`. Duplicate seq numbers are ACKed again without being re-executed, and out-of-order seq numbers are NAKed. A node reset is detected by a new `HELLO` or a boot counter, which aborts the cycle → `COM-003`. Full protocol: `CONFIGURATION_REFERENCE.md` §protocol.

## 8. Data and traceability

Each cycle gets the ID `FL-YYYYMMDD-NNNN`. That ID appears in the image filenames, CNN output, raw VOC samples, BME680 context, fusion inputs and outputs, every command/feedback event, and the dashboard record. Records are written as `INCOMPLETE` at cycle start and finalised at the end, so an interrupted cycle is never lost. Events go to JSONL (rotated) and cycle records to SQLite, with CSV export from the dashboard.

## 9. What V2 cannot verify with current hardware (honest status)

| Action | Best available status |
|---|---|
| Belt moved | `POSITION_FEEDBACK_OK` only when the next IR trips; otherwise `TIMED_OUT` |
| Light / fan on | `COMMAND_SENT` (no current sense). Light only: image brightness gives indirect evidence |
| Chute position | `UNVERIFIED`: command and travel time only, no position sensor |
| Fillet left into bin | `UNVERIFIED` unless an exit IR is fitted |
| E-STOP cuts power | Only a bench test can show this. Software sees the status input only |
