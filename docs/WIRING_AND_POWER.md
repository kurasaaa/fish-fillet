# Wiring and Power — RoboSort V2 on one 24 V 3 A supply

Status: **design only. Nothing here has been built or measured.** Follow the checks in order and power each rail alone first. Diagram: [wiring_diagram.png](wiring_diagram.png).

**Read these first:**
- 24 V kills 5 V parts instantly. Set every buck converter with a multimeter **before** connecting any load.
- Never feed 5 V into a Pi GPIO pin. Every signal into the Pi must be 3.3 V or less.
- Switch power off before changing any wire. Never unplug the motor while the driver is powered.

## 1. Check before buying or wiring

| # | Check | Why |
|---|---|---|
| 1 | Read the model on the black Autonics driver | The settings in §5 assume **MD2U-MD20** (photo too blurry to confirm). If different, stop and tell me |
| 2 | Read the voltage and watts on the LED light and the fan | §6 assumes 24 V. A 12 V load needs a fourth buck |
| 3 | Read the servo model and its voltage range | Sets buck C. Must be at least 5 A if stall current is unknown |
| 4 | TGS2603: bare sensor or module? | A bare sensor needs its own load resistor and heater wiring |
| 5 | Read the model on the 3 IR obstacle modules | §7 assumes FC-51 style (LM393 comparator, OUT LOW on detect, works from 3.3 V) |

## 2. Power tree

| Rail | From | Set to | Minimum rating | Feeds |
|---|---|---|---|---|
| 24 V MAIN | Supply, through main switch and 4 A slow fuse | 24 V | 3 A (supply) | Everything below |
| 24 V MOTION | MAIN, through the **E-STOP** contact | 24 V | 3 A | Stepper driver, buck C |
| 24 V LOADS | MAIN, through 1 A fuse | 24 V | 1 A | Light and fan relay contacts |
| Buck A | MAIN | **5.1 V** | 3 A continuous (use a 5 A module) | Raspberry Pi, which also powers both Arduinos and the camera by USB |
| Buck B | MAIN | **5.0 V** | 2 A | MQ-137, TGS2603, relay modules |
| Buck C | MOTION | **5.0–6.0 V**, within the servo's range | 5 A | Chute servo only |

Keep the servo on its own buck. Its current spikes would disturb the gas sensor readings, and a sagging 5 V rail can reset the Pi.

**Ground:** bring the supply V−, all buck IN− and OUT−, the driver DC−, the relay modules, and both Arduino GNDs back to one star point. The servo GND must reach the Uno GND, or the servo signal has no reference. Do not run motor or servo current through an Arduino GND pin.

## 3. Current budget (estimates, measure on the bench)

The driver's maximum draw is 3 A, the whole supply. **Set RUN current to 1.0 A/phase or less** (half the motor's 2.0 A rating). Its draw is estimated below by scaling that maximum.

| Load | Belt running | Camera station | Chute moving |
|---|---|---|---|
| Stepper driver | 1.5 A | 0.3 A (STOP current) | 0.3 A |
| Buck A: Pi, Arduinos, camera (at full 15 W) | 0.7 A | 0.7 A | 0.7 A |
| Buck B: gas sensors, relays (about 4 W) | 0.2 A | 0.2 A | 0.2 A |
| Buck C: servo (15 W worst case) | 0 | 0 | 0.7 A |
| Light (assumed 10 W) | 0 | 0.4 A | 0 |
| Fan (assumed 2 W) | 0.1 A | 0.1 A | 0.1 A |
| **Total from 24 V** | **2.5 A** | **1.7 A** | **2.0 A** |

This fits 3 A because the firmware never runs the belt and the chute together, and the light is only on with the belt stopped. Half current also means about half the torque: if the belt stalls, lower `conveyor.step_hz` first, then raise RUN current in small steps while measuring the 24 V current with a clamp meter or inline meter. Stay below 3 A.

## 4. Raspberry Pi 4

| Pi pin | Connects to | Notes |
|---|---|---|
| USB-C power | Buck A 5.1 V | Through a USB-C breakout or cut cable |
| USB | Uno R3 (motor node) | Data and 5 V |
| USB | CH340 board (sensor node) | Data and 5 V |
| USB or CSI | Camera | |
| BCM17 (pin 11) | Entry receiver OUT, **through divider** (§7) | |
| BCM27 (pin 13) | Camera-station receiver OUT, **through divider** | |
| BCM22 (pin 15) | VOC-station receiver OUT, **through divider** | |
| BCM23 (pin 16) | E-STOP auxiliary NC contact | Other side to Pi GND. Open = stopped |
| GPIO2/3 (pins 3/5) | BME680 SDA/SCL | BME680 power: 3.3 V (pin 1), GND (pin 6) |
| GND (pin 14) | Star ground | |

## 5. Motor node: Arduino Uno R3

| Uno pin | Connects to | Notes |
|---|---|---|
| D8 | Driver **CW** input | Step pulses (1-pulse mode) |
| D7 | Driver **CCW** input | Direction |
| D5 | Driver **HOLD OFF** input | High releases the motor |
| GND | Driver signal return | Each input is an isolated pair: match the terminal print on your unit |
| D9 | Servo signal | Servo red: external 5.3 V servo supply +. Servo brown: supply − **and** the Uno GND |
| D6 | Light relay IN | |

**Stepper driver (if MD2U-MD20):** DC+ to 24 V MOTION, DC− to star ground. Motor: find the A, B and two common wires with a multimeter and the Autonics wiring chart, and land them on the matching A, A-com, B and B-com terminals. Set the function switches to **1-pulse input** and **20-division**. RUN current: run the belt, read the voltage across CT+ and CT−, and target **1.5 V** (1.0 A = voltage × 2/3). Stop the motor before each adjustment. Set the STOP current trimmer to minimum.

**No chute switches.** D2, D3 and D4 are unused. The firmware cannot see whether the chute moved, so check it by eye during commissioning.

## 6. Sensor node: CH340 Arduino board

| Pin | Connects to | Notes |
|---|---|---|
| D7 | Fan relay IN | |
| GND | Star ground | |
| A0 | MQ-137 analog output | Module VCC: buck B. Output must stay within the Arduino's 0–5 V input range |
| A1 | TGS2603 output | See check 4 |

**Relays (both modules):** VCC buck B 5 V, GND star ground, IN as above. Check on the bench whether they are active-LOW, and match `relays.*.active_low`.

| Relay terminal | Light | Fan |
|---|---|---|
| COM | 24 V LOADS | 24 V LOADS |
| NO | Light + | Fan + |
| Load − | Star ground | Star ground |
| Extra | | 1N4007 across the fan: band to +, for a DC fan |

## 7. IR obstacle modules at the 3 stations

One reflective IR obstacle module (FC-51 style: IR LED + photodiode + LM393 comparator, model UNCONFIRMED) at each of the entry, camera and VOC stations. The module sees a fillet by the IR light the fillet reflects back.

| Part | Pin | Connects to |
|---|---|---|
| Module ×3 | VCC / GND | Pi **3.3 V** (pin 1 or 17) / Pi GND |
| Entry / camera / VOC module | OUT | BCM17 / BCM27 / BCM22 directly (no divider) |

Powering the modules from 3.3 V keeps OUT at or below 3.3 V, so the Pi pin is safe. Do **not** power them from 5 V while OUT goes straight to the Pi. If a module is unreliable at 3.3 V, power it from 5 V and add a 10 kΩ / 20 kΩ divider on OUT (10 kΩ to the pin, 20 kΩ from the pin to ground).

Mounting (reflective sensing depends on surface, unlike a beam):
- Mount each module on the side guide, looking **across** the belt, about 5–10 mm above the belt, so a thin fillet edge is still seen.
- Put a matte black backstop on the far side, or leave open space. A shiny far wall reflects and reads as a permanent fillet.
- Do not point a module down at the belt unless the belt is matte and dark: a light belt reflects and triggers it.
- Shield it from sunlight and the inspection light; strong IR in the room can trigger or blind it.
- Wet, glossy fillet skin can scatter IR. Test with real fillets, both pale and dark.

Setting up:
1. Run `python -m fishline bench sensors`.
2. Turn each module's blue trim pot until a fillet at the station reads BLOCKED and the empty belt reads clear, with some margin (the green OBS LED shows the same).
3. If a station reads BLOCKED when nothing is there, and clear with a fillet, set `ir_active_low = false` (all three must behave the same).
4. Re-check with the inspection light on, since it can change the reading.

With no sensor at the belt end, the discharge is recorded as UNVERIFIED.

## 8. E-STOP

Use a two-contact button. **Contact 1 (NC)** in series with the +24 V feed to the driver and buck C. This removes motion power without software. **Contact 2 (NC)** between BCM23 and Pi GND. Test it while the belt is running.

## 9. HiveMQ Cloud

The Pi needs internet access (Wi-Fi or Ethernet). Change the old HiveMQ password first, because it was written in the public V1 dashboard page, and create a separate **read-only** login for viewers. On the Pi:

```
export FISHLINE_HIVEMQ_USERNAME=<device username>
export FISHLINE_HIVEMQ_PASSWORD=<new password>
```

To watch from anywhere, open `fishline/dashboard/index.html` with `?cloud=<your hivemq host>` and enter the read-only login. That view cannot control the machine. Operator buttons work only on the Pi's page on the local network.

## 10. First power-up, in order

1. Everything disconnected: set bucks A, B and C with a multimeter.
2. Connect the Pi only. Then the Arduinos by USB. Flash both, with the new firmware.
3. `python -m fishline bench sensors`: adjust and check all three IR modules (§7).
4. Connect buck C and the servo, with the linkage **detached**. Run `bench chute REVIEW`, then FRESH and SPOILED. Adjust `chute.angle_*` in the config, then attach the linkage. Time the slowest move and set `chute.travel_ms` a little above it.
5. Connect the driver and motor, and set current (§5). Run `bench belt 3`. If the belt runs backward, set `conveyor.fwd_dir_high = false`.
6. Run `bench light on` and `bench light off`, and confirm the fan relay during a cycle.
7. Press the E-STOP during `bench belt 5`. The motor must stop at once.
8. After any pin or conveyor change run `python tools/gen_firmware_config.py` and reflash.
