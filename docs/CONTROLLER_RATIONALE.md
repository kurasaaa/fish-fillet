# Controller Rationale: why a Raspberry Pi + 2 Arduinos

> Status: design rationale (explanation only). The analog-noise argument in §3a is standard engineering practice and has **not been measured** on this build. See §6 for how to measure it.
> Sources: `V2_SYSTEM_ARCHITECTURE.md` §2 (authority), `HARDWARE_IO_MAP.md` (pins). User decision 2026-10-30: keep the V1 controllers, no ESP32.

**Summary:** each board does the job it is good at. The Pi does the "thinking": camera, CNN, decisions, dashboard and logs. The two Arduinos do the timing-critical, electrically messy I/O: one runs motion, the other reads the gas sensors.

One Arduino has enough pins for this machine. Two is a design choice, not a must-have. This document explains why we chose it and what it costs.

---

## 1. Why the Raspberry Pi

The Pi does work an Arduino can't do at all:

| Job | Why it needs the Pi |
|---|---|
| Camera capture (UGREEN USB or Pi Cam 3 NoIR) | An Arduino Uno has 2 KB of RAM. One 224×224 colour image is about 150 KB. |
| CNN inference (YOLO11n-cls / NCNN) | Needs an operating system, a fast CPU and hundreds of MB of RAM. |
| State machine, decision fusion, fault catalogue, cycle IDs | Needs the camera and CNN results, which only exist on the Pi. |
| Dashboard (web server), SQLite history, JSONL event logs, saved images | Needs networking and storage. |
| IR checkpoints, E-STOP status, BME680 (I²C) | Plain digital and I²C inputs. The Pi handles these fine. |

### Why the Pi doesn't do everything

1. **No analog input.** The Pi has no ADC, and the MQ-137 and TGS2603 give analog voltages. You'd need an extra ADC chip.
2. **3.3 V logic, not 5 V tolerant.** The MQ modules, the 5 V relay boards and probably the stepper driver inputs are 5 V. If a 5 V signal reaches a Pi pin, it can damage the Pi. An Arduino is a 5 V board, so it connects to these directly.
3. **Linux is not real-time.** Step pulses and servo pulses need steady timing. On Linux, Python can pause unpredictably at any moment (background tasks, memory cleanup, the CNN using the CPU). Those pauses cause missed steps and servo twitching. Also, if the Pi software crashes or freezes while it is driving the motor, nothing stops the belt.

## 2. Why Arduinos at all

An Arduino runs one small program on bare metal. Its timing is predictable, it boots in under a second, it doesn't crash from an OS update, and it can act as a local safety guard:

- **Heartbeat watchdog:** the Pi sends `HB` every 250 ms. If a node hears nothing for 1000 ms, it stops the belt, puts its relays in their safe state, holds the servo and reports `HB_LOST`. (Both timings are PROVISIONAL.) So if the Pi crashes, the machine stops instead of running blind.
- **Local interlock:** the motor node refuses belt motion while the chute is not at a confirmed position, whatever the Pi asks for.

This split is a common industrial pattern: a supervisory computer on top, deterministic I/O controllers underneath.

## 3. Why two Arduinos instead of one

The current split (from `HARDWARE_IO_MAP.md`):

| Motor node (Uno R3) | Sensor node (CH340) |
|---|---|
| Stepper step D8, dir D7, hold-off D5 | MQ-137 → A0 |
| Servo D9 | TGS2603 → A1 |
| Light relay D6, E-STOP sense D11, LED D13 | Fan relay D7 |

That is about 10 pins in total, and one Uno has 20. **Pin count is not the reason.** These are the real reasons:

### a) Electrical noise vs. sensitive analog readings (the strongest reason)
The stepper (up to 2.0 A/phase) and the servo draw large current pulses. They put noise on the ground and the 5 V rail. The gas sensors give small analog voltages, where a few millivolts matter, because the VOC features are Rs and Rs/R0, which come from those voltages. If the motor and the sensors share one board's ground and its ADC reference, motor noise ends up in the VOC data. With two boards, the "noisy power" side stays separate from the "quiet measurement" side.

### b) Timing doesn't collide
The motor node generates step pulses with `tone()` on Timer2, and `Servo.h` uses Timer1. The sensor node takes a 64-read average on each channel. On one board, the sampling loop, serial traffic and motion commands all compete for the same CPU and timers. Mistakes there show up as missed steps or as sensor samples with irregular timing. With two boards, each loop does one job.

### c) Fault isolation and clearer diagnostics
If the sensor node dies (loose USB, brownout, bad sensor wiring), the motor node still stops the belt cleanly and the Pi reports a sensor-node communication fault (`COM-*`, see `FAULT_DIAGNOSTICS.md`). The reverse also holds. With one board, a single failure takes out both motion and sensing, and the fault message can't tell you which half failed. The project requires that faults name the exact part that failed, and the split makes that easier.

### d) Simpler, smaller firmware
The Uno has only 2 KB of RAM. Each node's firmware (`firmware/motor_node/`, `firmware/sensor_node/`) is small, testable, and protected by its own watchdog. One combined program would be closer to the RAM limit and harder to verify.

### e) It's what V1 already had
V1 already used a motor Arduino plus a sensor Arduino. Keeping them (user decision 2026-10-30) reuses hardware that is already owned and tested. That costs ₱0 and avoids rework within the ₱20k budget.

## 4. What the split costs

- Two USB serial links to manage, each with sequence numbers, ACKs, a heartbeat and reset detection. More code, and more cables that can come loose.
- An extra board, although it is already owned.
- A shared ground still has to be wired properly between the Pi, both nodes and the power supplies (see `WIRING_AND_POWER.md`). Two boards reduce analog noise but don't remove the need for good wiring.
- **A single Arduino could work.** You would need careful grounding (or an ADS1115 ADC on its own reference), non-blocking firmware, and you would accept that one failure stops everything. Two boards is the more robust choice, not the only possible one.

## 5. Paper / defense wording

> "A Raspberry Pi runs the vision model, decision logic and operator interface, because these need an operating system and memory. Two Arduino I/O nodes handle deterministic actuation and 5 V analog sensing. Keeping the high-current motion node apart from the low-level gas-sensor node isolates motor noise from the VOC measurements, allows independent fault detection, and gives each node a local heartbeat watchdog that brings the machine to a safe state if the supervisor fails."

## 6. How to back the noise claim with data (not yet done)

Log MQ-137 and TGS2603 readings (raw mV) for a few minutes with the belt stopped, then with the belt running. Do it first on the two-node setup, then with the sensors moved onto the motor node's board. Compare the mean and standard deviation. Until this is done, treat §3a as SOFTWARE/DESIGN reasoning, not HARDWARE_VERIFIED.
