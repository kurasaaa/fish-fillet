> **Chute switches removed 2026-11-06 (user decision).** The chute is open loop. Any microswitch below is superseded; see `HARDWARE_IO_MAP.md`.

> **Partly superseded 2026-10-30.** The user chose to upgrade the V1 line (Pi + 2 Arduinos, DC motor + L298N, MQ-137 + TGS2603, USB or CSI camera, 3-bin chute). Wherever this file mentions an ESP32 or NEMA 23 stepper, see `V2_SYSTEM_ARCHITECTURE.md` and `HARDWARE_IO_MAP.md` instead.

# Component Selection — First Pass

Status: **Phase 1, revision 2.** Each entry gives the *required* specification (from a calculation or requirement), then the selected part and its verification status. Owned items are marked **USER-CONFIRMED (owned)**. Quantities and prices: [BILL_OF_MATERIALS.md](BILL_OF_MATERIALS.md). Rationale: decision log in [DESIGN_ASSUMPTIONS.md](DESIGN_ASSUMPTIONS.md) §4. Labels are defined at the top of DESIGN_ASSUMPTIONS.md.

## 1. Compute and control

| Function | Required spec | Selected | Status / notes |
|---|---|---|---|
| Supervisor + inference | Run YOLO-n-cls (and optional YOLO-n detect) with end-to-end p95 ≤ 2 s; CSI camera with manual controls; USB host | **Raspberry Pi 4B** (RAM 4 GB assumed, TBC), passive heatsink (fan if G1 shows throttling), 32 GB microSD | USER-CONFIRMED (owned). **Gate G1** ([CNN_AND_VOC_FUSION.md](CNN_AND_VOC_FUSION.md) §3). Supply 5.1 V/3 A per official PSU (DISTRIBUTOR); USB peripheral budget ≈ 1.2 A (UNVERIFIED) |
| Real-time controller | HW pulse counter, HW pulse generator, PWM, I2C, ≥ 12 usable GPIO, watchdog, USB serial | **ESP32 DevKit** (ESP32-WROOM-32 assumed, TBC) | USER-CONFIRMED (owned). PCNT supports edge counting and quadrature decoding (Espressif ESP-IDF docs). 3.3 V GPIO, not 5 V tolerant (confirm in datasheet). DevKit auto-reset on serial open — see SYSTEM_ARCHITECTURE §4.6 |
| Spare controller | — | Arduino (owned) | Not used |
| Field inputs | 24 V NPN sensors and E-stop monitor → 3.3 V, isolated | PC817-class opto-isolator module (4–8 ch) with 3.3 V pull-ups | UNVERIFIED module; slow but adequate for S1/S3 (edge timing error at 0.15 m/s ≈ 0.15 mm per 1 ms delay) |
| Belt-travel counter input | ≤ 200 Hz edges (20 slots × 0.955 rev/s × 2 edges = 38 Hz) | Slot-type optical sensor module at 3.3 V → PCNT | UNVERIFIED; generic module, LM393 output |
| Output buffer | 3.3 V logic → 5 V for DM542 opto inputs and servo PWM | 74AHCT125 at 5 V | UNVERIFIED — confirm DM542 input current (typ. opto LED, ~10 mA) is within the buffer's output rating |
| Operator interface | Species selection, status, faults; CYCLE START, RESET; LOAD/FAULT indication | Pi UI on owned monitor or via SSH/browser (TBC); 2 × 22 mm pushbuttons; LOAD/FAULT status on the Pi UI (panel LEDs cut in rev 3) | Monitor/keyboard ownership TBC |

## 2. Conveyor drive (MECHANICAL_DESIGN §4)

| Function | Required spec | Selected | Status |
|---|---|---|---|
| Drive motor | Pull-out torque ≥ 0.68 N·m at 57 rpm on 24 V (Ø50 pulley; see pulley-Ø table) | NEMA 23 hybrid stepper, 56 mm body, ≈ 1.2 N·m holding class, ≈ 2.8 A/phase; 76 mm body if owned pulley Ø ≥ 64 mm | UNVERIFIED — buy only a model with a published torque–speed curve (M-11) |
| Driver | 24 V, ≥ motor phase current, opto-isolated STEP/DIR/EN, ≥ 1/8 microstep, standstill current reduction | DM542-class microstep driver | UNVERIFIED (clones vary; check input thresholds and supply range) |
| Coupling | Motor shaft → owned pulley shaft, ≥ 2 N·m | Jaw coupling | Bore sizes after M-14 |
| Slip/jam check | Detect ≥ 15 mm discrepancy | 20-slot disc on idler shaft + slot sensor | Laser-cut/3D-printed disc |

## 3. Presence sensing

| Location | Required spec | Selected | Status |
|---|---|---|---|
| S1, S3 | Through-beam across ≤ 260 mm; beam ≤ 4 mm above belt; ambient-light immune; 24 V NPN | Generic M18 through-beam pair (emitter + receiver), 6–36 V, NPN NO/NC | UNVERIFIED (generic; spot size and response time undocumented — bench test M-06) |
| S2, O1–O3 | — | **Removed** (optional upgrade) | Consequences: D-15, FR-09, FR-15 |
| Chute positions | One confirmation per position | 3 sealed lever microswitches on a hub cam | UNVERIFIED |
| E-stop | 2 contacts (NC to K1 coil loop, second contact to ESP32 monitor), twist-release | 22 mm E-stop | Not a certified safety system (SR-01) |

## 4. Camera station (MECHANICAL_DESIGN §6)

| Function | Required spec | Selected | Status |
|---|---|---|---|
| Camera | FOV ≥ 300 × 200 mm; manual exposure/WB/focus | **Camera Module 3 NoIR** (IMX708, 12 MP) | USER-CONFIRMED (owned). Lens variant TBC (Q-13). No IR-cut filter → LED-only, light-tight hood, rig-specific training data |
| Lighting | Diffuse, flicker-free, CRI ≥ 90, no IR content, ≈ 10 W | 24 V high-CRI white LED strip + white diffuser sheet | CRI claim UNVERIFIED (supplier datasheet) |
| Software | NCNN / TFLite on Pi 4B | Ultralytics YOLO (AGPL-3.0) export; TF baseline | [CNN_AND_VOC_FUSION.md](CNN_AND_VOC_FUSION.md) §1 |

## 5. VOC station (MECHANICAL_DESIGN §7)

| Function | Required spec | Selected | Status |
|---|---|---|---|
| Amine/sulfur MOS | Fish-relevant: TMA, methyl mercaptan | **Figaro TGS2603** | Targets per Figaro docs (search summary); VH = VC = 5.0 V; RL ≥ 0.45 kΩ; heater ≈ 48 mA — **confirm on Figaro PDF** |
| Ammonia MOS (2nd channel) | NH3 (TVB-N component) | **Winsen MQ-137** (bare sensor, own load resistor — not a comparator module) — **USER-CONFIRMED** | **Winsen product page (checked):** VH 5.0 ± 0.1 V AC/DC; RH 29 ± 3 Ω; PH ≤ 900 mW; VC ≤ 24 V DC; RL adjustable; range 5–500 ppm NH3; Rs(air)/Rs(50 ppm NH3) ≥ 2; slope R200/R50 ≤ 0.6; preheat > 48 h; test conditions 20 ± 2 °C, 55 ± 5 % RH; also responds to organic amines (e.g. TMA). **Conflicts/unverified:** Winsen PDF (via search) gives RH 30 Ω and PH ≤ 950 mW (950 mW used for budgeting); absolute Rs range, operating T/RH range and cross-sensitivity to other gases not published |
| T/RH | Compensation input (FR-11) | **AHT20** breakout, I2C 3.3 V | UNVERIFIED accuracy; replaces BME688 |
| ADC | ≥ 16-bit, 4 ch, I2C | **TI ADS1115** module at 3.3 V | UNVERIFIED — confirm supply and input limits; MOS outputs (0–5 V) divided so inputs stay below its supply |
| ADC channel plan | — | A0 TGS2603, A1 MQ-137, A2 5V_SENS monitor (divider), A3 spare | Supply monitor enables the heater-voltage validity check |
| AFE | VC = 5.0 V; RL so sensor power is within limits; RC filter | TGS2603 RL ≈ 10 kΩ (PROVISIONAL); MQ-137 RL 20 kΩ socketed/trimmable, PROVISIONAL (Winsen gives no value; third-party suggests 2–47 kΩ) — final RL ≈ measured Rs in clean air so the output sits mid-range; VC = 5.0 V; dividers + RC | Schematic in Phase 4 |
| Purge | Ambient-air flush between fillets | 40 mm 5 V fan, MOSFET-switched | UNVERIFIED |

## 6. Sorting actuator (MECHANICAL_DESIGN §8)

| Function | Required spec | Selected | Status |
|---|---|---|---|
| Swivel chute actuator | ≥ 0.59 N·m design torque at ≤ ⅓ stall; 40° in ≤ 0.5 s; holds position | **DS3218-class** metal-gear servo, 6.0 V | Stall 19–21.5 kg·cm (reseller, DISTRIBUTOR); stall current unpublished (3 A budgeted) |
| Position proof | Each position confirmed | 3 microswitches (above) | — |
| Supply | 6.0 V, ≥ 3 A peak, behind K1 | 5 A class buck | UNVERIFIED |

## 7. Power (POWER_BUDGET.md)

| Function | Required spec | Selected | Status |
|---|---|---|---|
| Main PSU | 24 V, ≥ 132 W derated, carries 125 W all-coincident peak | **Mean Well LRS-150-24** | UNVERIFIED — confirm rating/derating; fallback LRS-200-24 |
| 5.1 V Pi | ≥ 3.4 A | 5 A adjustable buck | UNVERIFIED |
| 6 V servo | ≥ 3 A | 5 A adjustable buck | UNVERIFIED |
| 5 V sensors | ≥ 0.3 A, low ripple | 3 A buck + LC | UNVERIFIED |
| K1 | 24 V DC coil; contacts ≥ 10 A **DC** at 24 V | Power relay + socket | DC rating must be checked |
| Branch protection | Per POWER_BUDGET §1 | Inline blade fuse holders | — |
| Mains entry | Fused, switched, earthed | IEC C14 inlet module | Qualified person |

## 8. Mechanical

| Item | Spec | Selected | Status |
|---|---|---|---|
| Conveyor frame, belt, pulleys, bearings | — | **Owned conveyor** | USER-CONFIRMED (owned); measure M-14 |
| Motor mount | Bolts to owned frame, aligns motor to drive shaft | Steel/aluminium plate, slotted holes | Design after M-14 |
| Tunnel, chute, funnels | Washable, rigid enough | PP / HDPE sheet | PROVISIONAL |
| Camera hood | Light-tight, matte white inside | Coroplast or PVC foam board + blackout cloth | Not washable long-term (D-21) |
| Guards | Transparent, rigid | Polycarbonate offcuts | — |
