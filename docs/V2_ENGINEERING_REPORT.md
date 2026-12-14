# V2 Engineering Report

Date: 2026-10-30. Scope: `CLAUDE.md` Phase A–C (audit → design → implement, simulate, test, fix).
Status labels: **SIMULATED** (the logic was exercised against simulated hardware) · **SOFTWARE_TESTED** (unit/compile/real-model tests passed) · **HARDWARE_VERIFIED**: *nothing yet*.

## 1. What was inspected

The whole V1 repository (Pi code, both Arduino sketches, dashboard, docs, deployed `.env`, both `.keras` models and the 64 saved captures) → `docs/V1_AUDIT.md`. The existing V2 folder held a standalone ESP32 design. By the user's decision (2026-10-30) it is superseded for controllers, motor and sensors. Its mechanical work (camera hood, VOC tunnel, swivel chute) is kept.

## 2. Decisions taken with the user

Pi + 2 Arduinos as in V1 (no ESP32) · Autonics A6K-G264 stepper + step/direction driver (corrected 2026-11-06) · camera: UGREEN USB **or** Pi Camera 3 NoIR, selectable · VOC: MQ-137 + TGS2603 (MQ-3/5/9/135 removed) · 3-bin chute FRESH/SPOILED/REVIEW · `CLAUDE (1).md` became `CLAUDE.md` (the old spec is archived).

## 3. What changed vs V1

| Area | V1 | V2 |
|---|---|---|
| Sorting | belt reversed back to the loading end | servo swivel chute, 3 outlets, switch-confirmed positions; the belt only ever runs forward |
| Sequence | 1 229-line script with blocking sleeps | tick-driven state machine (24 states), injectable clock, explicit timeouts and safe states |
| Configuration | constants spread across 6 files + `.env` | one TOML file, validated per key; firmware headers generated with a hash check |
| Serial link | fire-and-forget text, replies not parsed | seq numbers, checksums, ACK/NAK, retries, duplicate suppression, heartbeat, reboot detection |
| Node safety | 30 s silence watchdog (motor only) | both nodes: 1 s heartbeat watchdog, interlocks enforced in firmware, run limits |
| Gas sensing | 5 MQ curve "ppm" values, invented thresholds, dead sensor read as clean air | raw mV; open/short/stuck/ADC-error detection; Rs/R0 only after calibration; no verdict without experimental limits |
| CNN | threshold 0.35 (could never trigger), class order in 3 places | threshold 0.80 (PROV), labels defined once, image validity checks, camera-domain check, late results discarded |
| Defect scan | failed open | fails closed → REVIEW |
| Decision | any check fails → reject | fusion policy with REVIEW; exhaustively tested so it never gives FRESH without complete evidence |
| Faults | `HALTED` until restart, generic log lines | 35-code catalogue naming component, observation, causes and checks; acknowledge + reset with preconditions |
| Traceability | timestamp-named images, no IDs | a cycle ID across image, CNN, VOC samples, environment, decision, commands and record; interrupted cycles kept |
| Dashboard | public static page, broker password embedded, 7 "ppm" tiles | local server: live machine view, timeline, diagnostics, history + CSV, validated operator settings, stale-data marking, simulation banner |
| Simulation/tests | bench scripts only | simulator speaking the real protocol, 46 scenarios, 83 automated tests, firmware compiled |

## 4. Bugs found and fixed

V1 (fixed by the V2 redesign): B1 dead MQ sensor → clean air → spoiled fish passes · B2 NaN/missing VOC value passes · B3 CNN confidence check impossible · B4 defect-scan error passes · B5 reverse-belt sorting · B6 stale VOC readings · B7 calibration/handshake failures ignored · B9 no cycle IDs · B10 motor commands unverified · B12 no reset path · B14 class order duplicated · B16 constants copied into test scripts (full list: V1_AUDIT §5).

Found during V2 simulation and testing, and fixed:
1. A false "chute moved by itself" fault, because node status lags a confirmed move by one heartbeat → drift is judged only from newer status frames.
2. A false belt-not-stopped interlock for the same reason → a wait of up to 1 s.
3. Node watchdog armed at HELLO → one node tripped while the Pi waited for the other node → arms on the first HB (simulator and firmware).
4. Centering run-on longer than the fillet → the fillet overshot the VOC station and was sampled off-target → new TRK-003 check invalidates that station's data.
5. In advisory mode a broken VOC station still allowed FRESH → now REVIEW.
6. A cycle that failed before discharge kept its unexecuted decision as the outcome → now `INSPECTION_FAILED`.
7. A sensor-node ADC failure would have looked like an "open circuit" → reported as an ADC error.
8. Firmware: the servo could jump to 90° on its first `attach()` → the angle is written before attach; the line buffer was enlarged for the longest status frame.
9. Docs/catalogue drift (four codes missing) → a test now enforces that every code is documented.

## 5. Tests actually executed

See `TEST_AND_SIMULATION_PLAN.md` §7. Summary: **89 pytest tests pass**, **both sketches compile for the Uno** without warnings, the **real V1 model runs through V2** with results identical to V1, and the **dashboard renders** real snapshots. No physical hardware was used.

## 6. Limitations: what the evidence does NOT show

- **The CNN is not shown to work.** On the 64 V1 captures it answered "fresh" 64 times, including for a relay module and an empty belt (V1_AUDIT §11, B18). No labelled test set was available, so no accuracy, precision or recall is claimed. The model is not validated for tilapia, nor for the NoIR camera.
- **VOC has no validated thresholds.** MQ-137/TGS2603 limits must come from labelled experiments per species. Until then VOC is advisory.
- **No movement can be fully verified** without extra sensors. Light and fan are `COMMAND_SENT` only, and discharge is `UNVERIFIED` unless an exit IR is fitted.
- The defect scan could not segment 31 % of the V1 captures (B19).
- Simulator geometry (belt speed 80 mm/s, station positions) is an assumption, not a measurement.
- The dashboard has no login. It is for a trusted LAN only.
- The remote MQTT/HiveMQ view from V1 was dropped. The exposed V1 credential must still be rotated.

## 7. Hardware work that blocks a safe physical trial

1. Answers to `HARDWARE_IO_MAP.md` §5: **stepper driver model and pins**, relay polarity, ADS1115 supply, TGS2603 circuit and RL, IR output levels, E-STOP wiring, servo model, exit IR.
2. Build the chute, fit the three position switches, set the angles.
3. Separate supplies: servo (5–6 V, ≥ stall current), sensor heaters (regulated 5 V), with a common ground and fuses.
4. A hardware E-STOP that cuts motor **and** servo power, plus an auxiliary contact to Pi BCM23. Prove it on the bench while software is commanding motion.
5. Bench tests 1–7 in `TEST_AND_SIMULATION_PLAN.md` §6, then calibrate the centering times and the VOC R0 values, and collect labelled data.

## 8. Independent review

A read-only goat-review of the safety-critical code ran after the tests passed. Its verdict was **FAIL**. Every finding was checked against the code and fixed. Regression tests and scenarios were added, and both sketches were recompiled without warnings.

## 9. Review findings and fixes

| # | Finding | Fix | Evidence |
|---|---|---|---|
| 1 HIGH | Firmware read `now = millis()` *before* the frame handler stamped `lastRx`/`beltStart`/`lightStart`/`moveStart`, so `now − x` could underflow. This would cause spurious heartbeat-lost trips, belt cut-offs, light cut-offs and chute timeouts on real boards (the simulator cannot show it) | `now` is read after `handle()` in both sketches | recompiled; reasoning only, no board available |
| 2 HIGH | A retransmitted safe-state STOP arriving after a newer command was refused as `out_of_order`, so the belt kept running; the Pi never checked the safe-state results | STOP/OFF commands always run (idempotent), and `lastSeq` never moves backwards; in FAULT the Pi re-sends unacknowledged safe-state commands every 2 s | `test_node_executes_retransmitted_stop_even_out_of_order` |
| 3 MED | The firmware checked chute confirmation only when the belt started; after CHUTE_TIMEOUT the belt could still be started | `loop()` stops the belt if the chute leaves its switch or is moving (`EVT,BELT_INTERLOCK`); CHUTE_TIMEOUT latches a block until a good move or HELLO | scenario F29 |
| 4 MED | Partial VOC sampling (3 of 10 samples) could still give a valid verdict | VOC is valid only with the full `sample_count` | `test_incomplete_voc_sampling_is_invalid`, scenario F28 |
| 5 MED | A fillet off the camera station (TRK-003) only produced a warning; the CNN result stayed usable | the CNN result is marked invalid → REVIEW | scenario N15 |
| 6 LOW-MED | HELLO did not make the outputs safe; a seq-0 non-HB frame could replay a stale reply | HELLO → safe outputs (and sampling stops); seq 0 is accepted only for HB | recompiled |
| 7 LOW | vision reply dropped if `captured` and `result` arrived in one poll · serial `readline` timeout could split a frame · reboot hidden if `EVT,BOOT` was lost · no AVR watchdog · I2C hang | messages buffered per cycle · partial lines re-assembled · `boot=` added to every ST frame and checked · motor node `wdt_enable(2 s)` (genuine Uno); sensor node uses `Wire.setWireTimeout` and reports −1 on an I2C fault (no WDT: CH340 clones often have the old bootloader, which boot-loops on WDT) | `test_reboot_detected_from_status_frame_when_boot_event_lost` |
