> **Chute switches removed 2026-11-06 (user decision).** The chute is open loop. Any microswitch below is superseded; see `HARDWARE_IO_MAP.md`.

> **Partly superseded 2026-10-30.** The user chose to upgrade the V1 line (Pi + 2 Arduinos, DC motor + L298N, MQ-137 + TGS2603, USB or CSI camera, 3-bin chute). Wherever this file mentions an ESP32 or NEMA 23 stepper, see `V2_SYSTEM_ARCHITECTURE.md` and `HARDWARE_IO_MAP.md` instead.

# Bill of Materials — Revision 3 (PHP 20,000 ceiling)

Status: **Phase 1, revision 3** (MQ-137 replaces MQ-135, USER-CONFIRMED; budget re-balanced, see §D). Ceiling: **≤ PHP 20,000 for everything not owned, contingency included** (USER-CONFIRMED). Specs and justification: [COMPONENT_SELECTION.md](COMPONENT_SELECTION.md). Loads: [POWER_BUDGET.md](POWER_BUDGET.md).

## Price labels — read first

- **E** = engineering *estimate* in PHP, **not quoted by any supplier and not verified**; treat as ± 30–50 %. No supplier availability is claimed. Get local quotes before buying.
- Contingency 15 % is included in the total because the estimates are unverified.

Source abbreviations: VER = manufacturer datasheet checked; DIST = distributor/reseller or search summary only; UNV = unverified.

## 0. Owned — USER-CONFIRMED (owned), ₱0

| Item | Use in design | Open point |
|---|---|---|
| Raspberry Pi 4 Model B | Supervisor, inference, records | RAM TBC (Q-11); G1 |
| Raspberry Pi Camera Module 3 NoIR (+ supplied CSI cable) | Station 1 camera | Lens variant TBC (Q-13) |
| ESP32 development board | Real-time controller | Variant/USB chip TBC (Q-12) |
| Arduino board | Not used (spare) | — |
| Conveyor belt system (frame, belt, pulleys, bearings) | Base machine | Measure M-14 |
| Makeshift 24 V supply | **Retired** (replaced by item 20) | — |

## A. Essential purchases

| # | Component | Manufacturer / model | Qty | Electrical rating | Mechanical rating | Function | Compatibility | Unit ₱ | Ext ₱ | Source | Lower-cost alternative | Risk |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **B1 Motion & sorting** | | | | | | | | | | | | |
| 1 | Stepper motor | NEMA 23, 56 mm, ≈ 1.2 N·m holding, ≈ 2.8 A/ph (model TBD) | 1 | via driver, 24 V bus | 57 mm frame | Conveyor drive | ≥ 0.68 N·m @ 57 rpm required | 1,500 E | 1,500 | UNV | NEMA 17 + 3:1 GT2 reduction (thin margin) | Torque curve unknown; pulley Ø (M-14) |
| 2 | Stepper driver | DM542-class | 1 | 24 V in, ≤ 4.2 A out | panel | Microstepping | Opto STEP/DIR via 5 V buffer | 1,000 E | 1,000 | UNV | TB6600-class | Clone quality |
| 3 | Jaw coupling | bores per motor/shaft | 1 | — | ≥ 2 N·m | Torque transfer | M-14 shaft Ø | 250 E | 250 | UNV | — | — |
| 4 | Motor mount plate | steel/Al, slotted | 1 | — | — | Mount to owned frame | M-14 | 300 E | 300 | UNV | — | Alignment |
| 5 | Slotted disc + slot sensor | 20-slot disc, LM393 slot module | 1 | 3.3 V | — | Belt-travel check | ESP32 PCNT | 150 E | 150 | UNV | — | Coarse resolution |
| 6 | Servo | DS3218-class, metal gear | 1 | 4.8–6.8 V, stall I unpublished | 19–21.5 kg·cm stall | Swivel chute | 6 V buck, PWM via buffer | 600 E | 600 | DIST | MG996R (torque margin too small — rejected) | No feedback |
| 7 | Microswitch | sealed lever | 3 | 3.3 V signal | — | Chute position proof | ESP32 inputs | 100 E | 300 | UNV | Hall + magnets | Splash |
| 8 | Chute bearing + hub | flanged | 1 | — | — | Swivel axis | servo horn | 300 E | 300 | UNV | — | — |
| **B2 Sensing & VOC** | | | | | | | | | | | | |
| 9 | Through-beam pair | generic M18, NPN, 6–36 V | 2 | 24 V | M18 | S1, S3 | Opto input | 500 E | 1,000 | UNV | Diffuse IR (rejected, gloss) | Thin-edge detection (M-06) |
| 10 | MOS sensor | Figaro TGS2603 | 1 | VH = VC = 5.0 V | TO-5 | TMA, mercaptan | ADS1115 via divider | 900 E | 900 | DIST (Figaro summary) | — | Not validated for fish |
| 11 | MOS sensor | **Winsen MQ-137 (bare) — USER-CONFIRMED** | 1 | VH 5.0 ± 0.1 V, ≤ 900–950 mW; VC 5.0 V (≤ 24 V allowed) | — | NH3 5–500 ppm, organic amines | ADS1115 via divider | 600 E | 600 | Winsen product page (checked) | MQ-135 (−₱400, broad, superseded) | NH3 in headspace may be < 5 ppm; cross-sensitivity unpublished |
| 12 | T/RH sensor | AHT20 breakout | 1 | 3.3 V I2C | — | Compensation | ESP32 I2C | 150 E | 150 | UNV | SHT31 (+₱150, better accuracy) | — |
| 13 | ADC | TI ADS1115 module | 1 | 3.3 V I2C | — | 16-bit VOC acquisition | ESP32 I2C | 250 E | 250 | UNV | — | Input limits |
| 14 | AFE parts | RL, dividers, RC, sockets | 1 lot | — | — | Signal conditioning | — | 300 E | 300 | UNV | — | — |
| 15 | Purge fan | 40 mm, 5 V | 1 | 5 V ~0.1 A | 40 mm | Cell purge | MOSFET | 150 E | 150 | UNV | — | — |
| 16 | Sensor cell | small Al box + stainless mesh | 1 | — | — | Diffusion cell | — | 300 E | 300 | UNV | — | No outgassing plastics |
| **B3 Compute & interface** | | | | | | | | | | | | |
| 17 | microSD | **owned (USER-CONFIRMED, Q-15)** | 1 | — | — | OS, records, images | Pi 4B | 0 | 0 | — | Buy 32 GB A1/A2 (₱350) | Wear |
| 18 | Pi 4B heatsink (passive) | — | 1 | — | — | Limit throttling | Pi 4B | 100 E | 100 | UNV | — | **Rev-3 cut:** fan dropped; G1 soak detects throttling → add fan (+₱100) if flagged |
| 19 | Interface board | perfboard, PC817 opto module, 74AHCT125, logic MOSFET, headers, pluggable terminals | 1 lot | 24 V in / 3.3 V, 5 V | — | Safe field I/O | ESP32 3.3 V | 500 E | 500 | UNV | — | Build quality |
| **B4 Power & protection** | | | | | | | | | | | | |
| 20 | 24 V PSU | Mean Well LRS-150-24 | 1 | 230 VAC → 24 V, 150 W class | enclosed | Main supply | All rails | 1,300 E | 1,300 | UNV | Unbranded 24 V 6 A (rejected: no reliable protection data) | Rating unverified |
| 21 | Buck converter | 5 A adjustable (XL4015-type) | 2 | 24 V in | — | 5.1 V Pi; 6 V servo | — | 250 E | 500 | UNV | — | Ripple, current claims |
| 22 | Buck converter | 3 A adjustable | 1 | 24 V in | — | 5V_SENS | — | 80 E | 80 | UNV | — | Ripple |
| 23 | LC filter parts | inductor, caps | 1 lot | — | — | Sensor rail filtering | — | 100 E | 100 | UNV | — | — |
| 24 | IEC inlet | C14, fused, switched | 1 | 230 VAC | panel | Mains entry, PE | PSU | 250 E | 250 | UNV | — | Mains: qualified person |
| 25 | Fuse holder + fuse | inline blade | 5 | 32 V DC | — | F1–F5 | — | 80 E | 400 | UNV | — | — |
| 26 | E-stop | 22 mm, 2 contacts, twist release | 1 | — | — | Emergency stop | K1 coil + ESP32 monitor | 400 E | 400 | UNV | — | Not certified |
| 27 | Relay K1 + socket | 24 V DC coil, ≥ 10 A DC contacts | 1 | — | — | Removes motion power | — | 350 E | 350 | UNV | — | DC contact rating |
| 28 | Pushbutton | 22 mm momentary | 2 | — | — | START, RESET | Opto/ESP32 input | 100 E | 200 | UNV | — | — |
| 29 | Status LEDs | **removed (rev-3 cut)** | 0 | — | — | LOAD/FAULT shown on the Pi UI | — | — | 0 | — | — | Operator must watch the screen; if the Pi/UI is down, link-loss safe stop still acts but is not indicated locally |
| 30 | Wire | 18/20/22 AWG stranded, shielded pair | 1 lot | — | — | Wiring | Sized in Phase 4 | 600 E | 600 | UNV | — | — |
| 31 | Terminal blocks | lever/screw | 1 lot | — | — | Distribution | — | 400 E | 400 | UNV | — | — |
| 32 | Glands, ties, ferrules | — | 1 lot | — | — | Strain relief | — | 300 E | 300 | UNV | — | — |
| 33 | Enclosure | ABS ~250 × 200 × 100 | 1 | — | — | Electronics housing | — | 600 E | 600 | UNV | — | No IP claim |
| **B5 Stations & mechanical** | | | | | | | | | | | | |
| 34 | LED strip | 24 V high-CRI white, 1 m | 1 | 24 V ~10 W | — | Camera lighting | 24 V bus | 400 E | 400 | UNV | — | CRI unverified |
| 35 | Diffuser | white PP / opal sheet | 1 | — | — | Diffuse light | — | 200 E | 200 | UNV | — | — |
| 36 | Camera hood | **reused board + dark cloth (rev-3 cut)** | 1 | — | 440 × 300 × 380 | Light-tight enclosure | NoIR | 0 | 0 | — | Buy coroplast + cloth (₱300) | Scrap board and opaque cloth on hand — USER-CONFIRMED (Q-19) (was: TBC); must still be light-tight and matte white inside |
| 37 | VOC tunnel | PP sheet or container | 1 | — | 300 × 220 × 80 | Station 2 | — | 300 E | 300 | UNV | — | — |
| 38 | Swivel chute | HDPE/PP sheet | 1 | — | 300 × 150 | Sorting | Servo hub | 400 E | 400 | UNV | — | — |
| 39 | Outlet funnels + bins | PP | 1 lot | — | — | Outputs | — | 300 E | 300 | UNV | — | — |
| 40 | Sensor brackets | — | 1 lot | — | — | S1, S3, slot sensor | — | 300 E | 300 | UNV | — | — |
| 41 | Guards | polycarbonate offcuts | 1 lot | — | — | Nip guards | — | 400 E | 400 | UNV | — | — |
| 42 | Fasteners | — | 1 lot | — | — | — | — | 400 E | 400 | UNV | — | — |

### Totals

| Group | ₱ (estimate) |
|---|---|
| B1 Motion & sorting | 4,400 |
| B2 Sensing & VOC | 3,650 |
| B3 Compute & interface | 600 |
| B4 Power & protection | 5,480 |
| B5 Stations & mechanical | 2,700 |
| **Subtotal** | **16,830** |
| Contingency 15 % | 2,525 |
| **Total (estimate)** | **19,355 — ₱645 under the ₱20,000 ceiling** |

The margin is thin and the prices are unverified: a 3.8 % overrun on the subtotal (≈ ₱645) uses it up. If quotes come in high, cut in the order listed in §C (lowest engineering cost first).

## B. Cuts and downgrades from revision 1 (essential total ≈ ₱99,000 → ₱19,355)

| Rev-1 item | Rev-2 | Saving (₱, est.) | Engineering cost |
|---|---|---|---|
| Raspberry Pi 5 8 GB + cooler + CSI cable | Owned Pi 4B | ≈ 9,550 | Slower CPU; G1 may fail → smaller input / laptop fallback |
| Camera Module 3 (standard) | Owned NoIR | 1,800 | No IR-cut: light-tight hood, LED-only, rig-specific training data |
| Pico 2 | Owned ESP32 | 400 | 3.3 V non-5 V-tolerant I/O, auto-reset-on-serial-open to handle, Wi-Fi stack unused |
| New aluminium-extrusion frame, belt, pulleys, shafts, bearings, levelling feet | Owned conveyor | ≈ 19,400 | Geometry unknown until M-14; belt material/food-contact unknown |
| Stainless sheet fabrication | PP/HDPE/coroplast | ≈ 6,000 → 1,000 | Less durable and less hygienic; no food-contact claim |
| Omron E3Z-T61 × 3 | Generic M18 × 2 | 9,500 | Undocumented spot size/response; S2 removed → tunnel arrival not sensed |
| Outlet sensors O1–O3 | Removed | 1,800 | Sort result inferred, not confirmed; stuck/wrong-outlet fillet not detected |
| 600 PPR encoder | Slotted disc | 1,050 | Slip detection at ≈ 3.9 mm per edge instead of 0.065 mm (adequate for ±15 mm windows) |
| Feetech STS3215 + bus adapter | DS3218-class + 3 microswitches | 1,900 | No position/load telemetry; stall seen only as timeout; stall current unknown |
| TGS2602 | MQ-135 (rev 2) → **MQ-137 (rev 3, USER-CONFIRMED)** | 300 | Heater ≤ 900–950 mW vs 280 mW; less documentation; NH3-targeted instead of NH3/H2S |
| BME688 | AHT20 | 1,050 | Loses the BME688 gas channel; T/RH only |
| Pump, 3-way valve, carbon filter, PTFE line, machined cell | Passive diffusion cell + fan | ≈ 2,350 | Baseline = ambient air (room odours/humidity); slower, less repeatable response; sensors nearer moisture |
| 240 W PSU, 12 V rails, 5 V logic buck | 150 W PSU, 24 V LEDs, ESP32 on Pi USB | ≈ 2,300 | Less PSU headroom (see POWER_BUDGET §3) |
| Pilot lamps, large enclosure, DIN rail/terminals | LEDs, small ABS box, lever terminals | ≈ 3,000 | Less tidy, harder to service |
| SHT31 → AHT20, smaller heatsink, thinner diffuser, simpler motor plate | (rev-2 first pass trims) | 450 | Slightly lower T/RH accuracy |

Safety essentials kept: E-stop with hardware relay, fused IEC inlet, per-rail DC fusing, enclosed branded PSU, guards.

## C. Optional upgrades (not in total), in recommended order if money becomes available

| # | Item | Restores | ₱ (E) |
|---|---|---|---|
| O1 | S2 through-beam at tunnel entry | Independent tunnel-arrival check | 500 |
| O2 | Outlet sensors O1–O3 (generic M18) | Confirmed sort result (FR-15 full) | 1,500 |
| O3 | Pumped sampling kit (pump, 3-way valve, carbon filter, PTFE tube) | Zero-air baseline, repeatable exposure (if M-10 fails) | 2,000 |
| O4 | TGS2602 third MOS channel | Documented NH3/H2S channel | 900 |
| O5 | Feetech STS3215 + adapter | Servo position/load telemetry | 2,800 |
| O6 | 600 PPR encoder | Fine slip measurement | 1,000 |
| O7 | LRS-200-24 instead of LRS-150-24 | PSU headroom | +400 |

## D. Revision-3 re-balance (MQ-137)

MQ-137 (₱600 E) replaced MQ-135 (₱200 E): +₱400 → subtotal 17,630, total 20,275 — **₱275 over**. The first three cuts of the published cut order were applied (smallest engineering cost first) until under the cap:

| Cut | Saving | Engineering cost |
|---|---|---|
| Item 18: Pi heatsink fan → passive heatsink | ₱100 | Higher throttling risk; G1 soak test detects it; fan restored if flagged |
| Item 29: panel LOAD/FAULT LEDs removed; status on Pi UI | ₱50 | No local indication if the Pi UI is down (safe stop still works) |
| Item 36: hood from reused board + cloth on hand | ₱300 | Materials on hand — USER-CONFIRMED (Q-19) |

Result: subtotal ₱17,180, total ₱19,757.

User then confirmed an owned microSD (Q-15): item 17 → ₱0 (−₱350). **Current: subtotal ₱16,830, total ₱19,355.**

If still over budget after quotes, choose the next cut by lowest engineering cost. Do **not** cut E-stop, K1, fusing, the branded PSU or the opto/buffer interface.
