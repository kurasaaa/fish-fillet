> **Partly superseded 2026-10-30.** The user chose to upgrade the V1 line (Pi + 2 Arduinos, DC motor + L298N, MQ-137 + TGS2603, USB or CSI camera, 3-bin chute). Wherever this file mentions an ESP32 or NEMA 23 stepper, see `V2_SYSTEM_ARCHITECTURE.md` and `HARDWARE_IO_MAP.md` instead.

# Power Budget and Power Tree (initial)

Status: **Phase 1, revision 2.** Rebased on Pi 4B, ESP32, hobby servo, 24 V LEDs and the reduced sensor set. Load currents marked UNVERIFIED are estimates to be replaced by datasheet values and bench measurements (M-12). Wire gauges, voltage drop, final fuse coordination and schematics: Phase 4 (`docs/ELECTRICAL_DESIGN.md`, `docs/WIRING_SCHEDULE.md`, `electronics/schematics/`).

The user's existing makeshift 24 V supply is **replaced** by a proper enclosed PSU (USER-CONFIRMED request).

## 1. Architecture (D-20, amends D-10)

```mermaid
flowchart TD
  AC["230 VAC: fused, switched IEC inlet; PE to frame"] --> PSU["PSU 24 V, 150 W class, enclosed"]
  PSU --> BUS["24 V distribution + 0 V star point"]
  BUS --> F1["F1 5 A"] --> K1["K1 E-stop relay (NO contact)"] --> MOT["24V_MOTION"]
  MOT --> DRV["DM542-class driver → NEMA 23"]
  MOT --> F1b["F1b 5 A"] --> B6["Buck 24→6.0 V, 5 A class"] --> SRV["DS3218-class servo"]
  BUS --> F2["F2 2 A"] --> BP["Buck 24→5.1 V, 5 A class"] --> PI["Pi 4B (USB-C) + camera"]
  PI -- "USB 5 V + data" --> ESP["ESP32 DevKit, 74AHCT125 buffer, opto pull-ups (3.3 V)"]
  BP --> FAN["Purge fan (MOSFET)"]
  BUS --> F3["F3 1 A"] --> BS["Buck 24→5.0 V + LC filter<br/>5V_SENS"] --> VOC["TGS2603 + MQ-137 heaters and VC,<br/>ADS1115 + AHT20 (3.3 V from ESP32 rail)"]
  BUS --> F4["F4 1 A"] --> LED["24 V LED strip (camera hood)"]
  BUS --> F5["F5 1 A"] --> SENS["S1, S3 through-beams, K1 coil, E-stop loop"]
```

- The motion rail (stepper driver, servo buck) is removed by the hard-wired E-stop through K1. Pi, ESP32, VOC heaters and sensors stay powered so the fault is reported and the MOS sensors stay warm.
- The ESP32 is powered **only** from the Pi's USB port: no second 5 V source on the DevKit, so no back-feed between rails.
- Fuse ratings are provisional (≈ 1.5–2.5 × branch peak, below eventual wire ratings).

## 2. Load table

DC-DC efficiency η = 0.90 assumed (UNVERIFIED). Power at 24 V = output power / η.

| Load | V | I cont (A) | I peak (A) | P cont (W) | P peak (W) | @24 V cont (W) | @24 V peak (W) | Source |
|---|---|---|---|---|---|---|---|---|
| Stepper driver + NEMA 23 | 24 | 1.50 | 3.00 | 36.0 | 72.0 | 36.0 | 72.0 | A-19 UNVERIFIED (conservative) |
| LED strip, 24 V | 24 | 0.42 | 0.42 | 10.0 | 10.0 | 10.0 | 10.0 | PROVISIONAL |
| S1 + S3 through-beam pairs | 24 | 0.06 | 0.06 | 1.4 | 1.4 | 1.4 | 1.4 | UNVERIFIED (generic) |
| K1 coil + E-stop loop | 24 | 0.045 | 0.045 | 1.1 | 1.1 | 1.1 | 1.1 | UNVERIFIED |
| DS3218-class servo (idle / stall) | 6.0 | 0.10 | 3.00 | 0.6 | 18.0 | 0.7 | 20.0 | Stall current not published — 3 A budgeted, UNVERIFIED |
| Raspberry Pi 4B + Camera Module 3 | 5.1 | 1.47 | 3.00 | 7.5 | 15.3 | 8.3 | 17.0 | 5.1 V/3 A (15.3 W) official PSU rating (DISTRIBUTOR); typical load UNVERIFIED |
| ESP32 DevKit (via Pi USB; Wi-Fi off) | 5.1 | 0.15 | 0.25 | 0.8 | 1.3 | 0.8 | 1.4 | UNVERIFIED (double-counted inside Pi envelope — conservative) |
| Purge fan, opto pull-ups, buffer | 5.1 | 0.12 | 0.12 | 0.6 | 0.6 | 0.7 | 0.7 | UNVERIFIED |
| VOC: TGS2603 heater ≈ 48 mA + MQ-137 heater ≤ 190 mA (≤ 950 mW; Winsen page says ≤ 900 mW) + VC/ADC/AHT20 ≈ 20 mA | 5.0 | 0.26 | 0.26 | 1.3 | 1.3 | 1.4 | 1.4 | MQ-137: Winsen page/PDF; TGS2603: search summary — confirm |
| **Total on 24 V bus** | | | | | | **60.5 W (2.52 A)** | **125.1 W (5.21 A)** | |

## 3. Simultaneous-peak cases

| Case | 24 V bus |
|---|---|
| All peaks coincident (interlocks prevent belt motion and servo motion together) | **125.1 W / 5.21 A** |
| Belt accelerating, servo idle (normal worst case) | **105.7 W / 4.41 A** |
| Servo stalled, stepper holding at ≈ 1.0 A | **77.1 W / 3.21 A** |

**PSU sizing:** normal worst case 105.7 W × 1.25 = **132.2 W**; the all-coincident 125.1 W must also be carried without shutdown (interlock-failure case). A **24 V, 150 W class** enclosed SMPS covers both (125.1 W ≈ 83 % of 150 W). Candidate: **Mean Well LRS-150-24** — rated current, temperature derating and inrush **not verified** (datasheet fetch failed); if its derated output at the enclosure temperature is below 132 W, step up to LRS-200-24 (≈ +₱400, would need an equal cut elsewhere to stay within budget). The stepper figures are conservative: a chopper driver draws far less supply current than its phase current at 57 rpm.

Mains current ≈ 125.1 W / 0.88 (PSU η, UNVERIFIED) / 230 V ≈ **0.62 A** RMS before power factor. Inlet fuse per PSU datasheet.

## 4. Converter sizing

| Converter | Peak load | Rating | Note |
|---|---|---|---|
| 24→5.1 V (Pi + ESP32 + fan) | ≈ 3.4 A | 5 A class adjustable buck (XL4015-type, UNVERIFIED) | Set 5.1 V at the Pi end under load; USB-C pigtail, not GPIO 5 V pins (keeps the Pi's input protection in circuit) |
| 24→6.0 V servo | 3 A (stall, budgeted) | 5 A class adjustable buck | Large output capacitor near servo for move transients |
| 24→5.0 V sensors | 0.26 A | 3 A class buck + LC filter | Heaters need 5.0 ± 0.2 V (TGS) / 5.0 ± 0.1 V (MQ-137) at the sensor pins — trim at the sensor, verify ripple. An LDO stage may be added in Phase 4 if ripple affects readings |

## 5. Protection and grounding (outline — Phase 4)

- One source (PSU); every rail fused at the distribution point (SR-07); TVS on buck inputs.
- Inductive loads: flyback diode on the fan and K1 coil; MOSFET low-side switching.
- Grounding: 0 V star point at the distribution bar. Stepper and servo returns go straight to it. VOC analog ground joins only at the ADS1115. The Pi–ESP32 USB cable also joins 0 V; 24 V sensor inputs and the DM542 inputs are opto-isolated, which limits loops. PE bonds frame, PSU earth and enclosure; never used as a signal return.
- Brown-out: Pi/ESP32 and VOC on separate bucks from the motion rail.

## 6. Open items

M-12 measurements; LRS-150-24 rating and derating; buck module datasheets; DS3218 stall current; wire gauge and voltage-drop per branch; enclosure thermal check.
