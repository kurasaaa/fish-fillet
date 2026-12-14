> **Partly superseded 2026-10-30.** The user chose to upgrade the V1 line (Pi + 2 Arduinos, DC motor + L298N, MQ-137 + TGS2603, USB or CSI camera, 3-bin chute). Wherever this file mentions an ESP32 or NEMA 23 stepper, see `V2_SYSTEM_ARCHITECTURE.md` and `HARDWARE_IO_MAP.md` instead.

# System Architecture

Status: **Phase 1, revision 2 (2026-10-21).** Rebased on owned hardware (Pi 4B, Camera Module 3 NoIR, ESP32, existing conveyor) and a PHP 20,000 purchase ceiling. Decision IDs (D-xx), assumptions (A-xx), gates (G-x): [DESIGN_ASSUMPTIONS.md](DESIGN_ASSUMPTIONS.md). Vision/VOC/fusion detail: [CNN_AND_VOC_FUSION.md](CNN_AND_VOC_FUSION.md).

## 1. Overview

The owned belt conveyor (provisional 1.5 m centres, 200 mm belt) carries one fillet at a time through:

1. **Load zone** → through-beam **S1** (detection + length measurement)
2. **Station 1 — Camera/CNN**: enclosed light hood, overhead Camera Module 3 NoIR, LED-only lighting
3. **Station 2 — VOC**: semi-enclosed tunnel with a passive diffusion sensor cell on its roof (TGS2603 + MQ-137 + AHT20, USER-CONFIRMED); fan purge between fillets
4. **Discharge** → through-beam **S3** (fillet leaves belt) → **3-position swivel chute** (hobby servo, one microswitch per position) → FRESH / REJECT / SPOILED bins

Two computers: the **ESP32** real-time controller owns everything that moves or must be deterministic; the **Raspberry Pi 4B** supervisor owns imaging, YOLO inference, VOC features, species profiles, fusion and records. The controller defaults to safe behaviour if the supervisor is silent.

## 2. Block diagram

```mermaid
flowchart LR
  subgraph MAINS["230 VAC (qualified person)"]
    AC[IEC inlet, fuse, switch] --> PSU[24 V 150 W SMPS]
  end
  PSU --> DIST[24 V fused distribution]
  DIST -->|E-stop relay K1| MOT[24V_MOTION]
  MOT --> DRV[DM542-class driver] --> M1[NEMA 23 stepper]
  MOT --> B6[Buck 6 V] --> SRV[DS3218-class servo, swivel chute]
  DIST --> BP[Buck 5.1 V] --> PI[Raspberry Pi 4B supervisor]
  PI -- "USB serial (power + data)" --> MCU[ESP32 DevKit controller]
  DIST --> BS[Buck 5 V + LC filter] --> VOC[TGS2603, MQ-137 heaters/VC, ADS1115, AHT20]
  DIST --> LED[24 V LED strip, camera hood]
  DIST --> SENS[S1, S3 through-beams, K1 coil, E-stop loop]
  CAM[Camera Module 3 NoIR] -- CSI --> PI
  SENS -- opto-isolated --> MCU
  SW[3 chute position switches] --> MCU
  SLOT[Idler slotted disc + slot sensor] -- PCNT --> MCU
  ES[E-stop NC] --> K1[Relay K1 coil]
  ES -- monitor contact via opto --> MCU
  MCU -- "STEP/DIR/EN via 5 V buffer" --> DRV
  MCU -- "PWM via 5 V buffer" --> SRV
  MCU -- I2C 3.3 V --> VOC
  MCU -- MOSFET --> FAN[Purge fan]
  PI --> LOG[(microSD: records, images, profiles)]
  PI --> HMI[Monitor/SSH UI: species select, status, faults]
```

## 3. Responsibility split

| Function | ESP32 controller (deterministic) | Pi 4B supervisor (non-real-time) |
|---|---|---|
| Conveyor motion | Step pulses (RMT or MCPWM), ramps, stop-at-distance, hold | Requests moves by ID |
| Presence/position | Edge capture of S1, S3 with step count + µs timestamp; position windows; length measurement | Logs |
| Slip/jam | Commanded steps vs idler slot pulses (PCNT); travel timeouts | — |
| Camera | Reports `AT_CAMERA(id)` after settle | Locked capture, image validation |
| CNN | — | YOLO-n-cls (NCNN/TFLite), optional YOLO-n detect for validation |
| VOC | Fan control, ADS1115 + AHT20 sampling at fixed rate, timestamped stream | Baseline, features, validity, per-profile timing |
| Species profile | Receives motion parameters per cycle | Owns profile selection, versioning, hash |
| Fusion | Refuses `SORT` to FRESH/SPOILED without a decision for the current token | `rule_v0` (EXPERIMENTAL) |
| Sorting | Servo PWM; checks position switch; belt/chute interlock | Sends `SORT(id, outlet)` |
| Output | S3 window + switch held during discharge (inferred result) | Records result |
| E-stop / faults | K1 removes motion power in hardware; ESP32 monitors and latches | Displays fault + recovery steps |
| Watchdog | Task watchdog; heartbeat loss > 500 ms → stop, chute → REJECT | Detects controller loss/reset → FAULT |
| Logging | Event ring buffer | JSON Lines records + images |

## 4. Option comparisons

### 4.1 Conveyor drive (D-02 amended by D-19)

| Option | Positioning | Hold at stop | Jam detect | Cost | Verdict |
|---|---|---|---|---|---|
| NEMA 23 stepper + DM542-class driver, direct drive, slotted-disc travel check | + | + | o coarse (≈ 3.9 mm/edge) — enough for ±15 mm windows | + ≈ ₱2.5 k | **Selected** |
| Same with 600 PPR encoder | + | + | + | + ₱800 | Optional upgrade |
| 24 V DC gearmotor + encoder + H-bridge | o PID | o | + | o | Alternative if owned conveyor already has a gearmotor (M-14) |
| AC gearmotor + VFD | – | o | – | – | Rejected |

### 4.2 Presence sensing (D-03 → D-15)

| Option | Wet/glossy | Colour-independent | Ambient light | Cost (S1+S3) | Verdict |
|---|---|---|---|---|---|
| Generic M18 through-beam pair, NPN, 24 V | + | + | o (documentation thin) | ≈ ₱1,000 | **Selected** |
| Omron E3Z-T61 through-beam | + | + | + IP67, 1 ms (DISTRIBUTOR) | ≈ ₱7,000 | Rejected on cost; upgrade path |
| Diffuse IR modules (E18-type) | – reflectivity varies | – | o | ≈ ₱500 | Rejected — would misdetect dark skin / glossy flesh |
| Ultrasonic | o | + | + | low | Rejected — beam too wide for 5 mm fillets |
| Camera-based detection | + | + | needs hood | 0 | Used as **secondary** check at Station 1 only |

S2 (tunnel entry) and O1–O3 (outlets) are optional (≈ ₱500 and ₱1,500); consequences in D-15.

### 4.3 Compute for CNN (D-04 → D-13)

| Option | Latency | Camera | Cost | Verdict |
|---|---|---|---|---|
| **Raspberry Pi 4B (owned)**, CPU, NCNN/TFLite | **unknown — gate G1** | + CSI, picamera2 manual controls | ₱0 | **Selected, conditional on G1** |
| Laptop | + | USB camera (NoIR CSI camera unusable) | ₱0 if owned (Q-08) | Fallback |
| Raspberry Pi 5 | + | + | ≈ ₱7–10 k | Rejected (budget) |
| Accelerator (Coral/Hailo) | + | + | ≥ ₱4 k (UNVERIFIED) | Rejected (budget; Pi 4B compatibility to check) |
| Microcontroller (ESP32/Arduino) | – | – | — | Rejected for CNN |

### 4.4 VOC sensing (D-06 → D-16 → D-24, D-07 → D-17)

| Technology | Relevant analytes | Selectivity | Heater power | Cost | Verdict |
|---|---|---|---|---|---|
| Figaro TGS2603 | TMA, methyl mercaptan, H2S (Figaro docs) | Low | ≈ 0.24 W (48 mA at 5 V, search summary — confirm) | ≈ ₱900 | **Selected** (most fish-relevant) |
| **Winsen MQ-137** | NH3 5–500 ppm; Winsen also lists organic amines e.g. trimethylamine; other cross-sensitivities not published | Low (NH3-targeted, MOS) | ≤ 900 mW (Winsen page) / ≤ 950 mW (Winsen PDF); heater 29–30 Ω; VH 5.0 ± 0.1 V; preheat > 48 h | ≈ ₱600 | **Selected — USER-CONFIRMED** (D-24) |
| Winsen MQ-135 | NH3, NOx, alcohol, benzene, smoke (broad) | Very low | ≤ 950 mW | ≈ ₱200 | Superseded by MQ-137 (D-24) |
| Figaro TGS2602 | NH3, H2S, toluene (VERIFIED rev 11/20) | Low | 280 mW | ≈ ₱900 | Optional (better documented than MQ-series) |
| Bosch BME688 | T/RH/P + MOS | Low | small | ≈ ₱1,200 | Rejected (budget) — AHT20 gives T/RH |
| Electrochemical / PID | specific / broad | High / low | — | high | Rejected |

**Sampling (D-17):** sensor cell (small aluminium box) on the tunnel roof, separated by a stainless mesh splash barrier. During exposure the fan is off and headspace diffuses into the cell. Between fillets the fan draws ambient air through tunnel and cell (purge) until baseline returns within tolerance. Measured relative to the purge baseline taken just before each fillet. Upgrade if signal is weak (M-10): pump + 3-way valve + carbon zero-air (≈ ₱2,000).

**Scientific limitation:** manufacturer-stated detection ≠ correlation with freshness ≠ validated classification, per species. Only the first exists now ([CNN_AND_VOC_FUSION.md](CNN_AND_VOC_FUSION.md) §4).

### 4.5 Sorting mechanism (D-08 kept; actuator D-09 → D-18)

| Option | Wet fillet | Actuator load | Outlets | Position proof | Cost | Verdict |
|---|---|---|---|---|---|---|
| Swivel chute + DS3218-class hobby servo + 3 microswitches | + gravity | ≈ 0.2 N·m | 3 | switch per position | ≈ ₱1,200 | **Selected** |
| Swivel chute + STS3215 serial servo | + | same | 3 | encoder + load readback | ≈ ₱2,800 | Upgrade |
| Paddle across belt | o | friction of sticky fillet | 2–3 | — | low | Alternative |
| Pneumatic pusher | o | — | 2–3 | — | high (compressor) | Rejected |
| Belt reversal | — | — | — | — | — | **Forbidden** |

### 4.6 Controller and communication (D-05 → D-14)

| Option | Deterministic I/O | Step / counter HW | Cost | Verdict |
|---|---|---|---|---|
| **ESP32-WROOM-32 DevKit (owned, variant TBC)** | + ESP-IDF/FreeRTOS, Wi-Fi off | RMT/MCPWM for STEP, PCNT for counting, LEDC for servo | ₱0 | **Selected** |
| Arduino (owned, spare) | o | – no HW counter on AVR; 5 V logic | ₱0 | Not used (could later serve as an isolated I/O expander, not needed) |
| Pico 2 / STM32 | + | + | ₱400+ | Rejected (budget, owned alternative) |

**ESP32 constraints to respect (confirm against the Espressif datasheet; UNVERIFIED here):**
- GPIO are 3.3 V, **not 5 V tolerant**. All 24 V sensor/E-stop signals enter through PC817-class opto-isolators pulled up to 3.3 V. STEP/DIR/EN and servo PWM leave through a 74AHCT125 buffer powered at 5 V (accepts 3.3 V input, outputs 5 V) — DM542 input current/threshold still to be checked.
- Avoid flash pins GPIO6–11 and strapping pins (GPIO0, 2, 5, 12, 15) for field I/O; GPIO34–39 are input-only without internal pull-ups.
- Internal ADC is non-linear and noisy → **external ADS1115** for VOC (powered at 3.3 V; MOS outputs scaled by dividers so inputs never exceed its supply).
- **DevKit auto-reset:** opening the USB serial port toggles DTR/RTS, which on most DevKits resets the ESP32. The Pi must open the port with DTR/RTS held inactive; firmware treats any unexpected reset as `F_CONTROLLER_RESET` (motion off, chute unpowered until re-home).

**Link Pi 4B ↔ ESP32:** USB serial via the DevKit's USB-UART bridge (CP2102 or CH340, Q-12), 921600 baud or lower if errors. COBS framing + CRC-16 + sequence numbers + ACKs; Pi heartbeat every 100 ms; > 500 ms silence → safe stop. The ESP32 is powered from the Pi's USB port only (no second 5 V source → no back-feed), current within the Pi 4B USB budget (≈ 1.2 A total, UNVERIFIED).

### 4.7 Power architecture (D-10 → D-20)

Single 24 V 150 W SMPS; DC-DC bucks for 5.1 V (Pi), 6 V (servo, switched by K1), 5 V sensor rail (filtered). LEDs run directly on 24 V. Details: [POWER_BUDGET.md](POWER_BUDGET.md).

## 5. Software modules (Phase 5)

ESP32 firmware (ESP-IDF): `motion`, `io_capture`, `tracking`, `sorter`, `voc_acq`, `link`, `safety`.
Pi 4B: `vision` (capture, validate, infer), `voc` (baseline, features, validity), `profiles`, `fusion`, `records`, `orchestrator` (state machine), `monitoring` (UI, logs).
State machine: [STATE_MACHINE.md](STATE_MACHINE.md). Fusion policy and species profiles: [CNN_AND_VOC_FUSION.md](CNN_AND_VOC_FUSION.md) §5–§6.
