# Hardware I/O Map — V2

Every row is tagged with its source. **V1** means the value was read from V1 code or config. **NEW** means it is a V2 proposal. **UNCONFIRMED** means it must be checked on the real hardware before power-up. This table is the human-readable view; once implementation starts, the values live in `config/machine_config.toml`.

## 1. Raspberry Pi 4B (3.3 V logic — no input may exceed 3.3 V)

| Signal | BCM | Dir | Active | Pull | Source | Notes |
|---|---|---|---|---|---|---|
| ENTRY IR | 17 | in | LOW = fillet (typical, UNCONFIRMED) | up | V1 pin | IR obstacle module (FC-51 style, model UNCONFIRMED). Power it from Pi 3.3 V so OUT never exceeds 3.3 V (WIRING_AND_POWER.md §7) |
| CAMERA IR | 27 | in | same | up | V1 pin | same |
| VOC IR | 22 | in | same | up | V1 pin | same |
| ESTOP_STATUS | 23 | in | HIGH = stopped | up | V1 | open wire reads stopped (fail-safe). The contact must be an auxiliary contact of the E-STOP, not the power contact |
| EXIT_IR (optional) | 24 | in | LOW | up | NEW, UNCONFIRMED | only if fitted; lets the system confirm the discharge |
| BME680 SDA/SCL | 2/3 (I2C1) | — | — | board | NEW | 3.3 V, address 0x76 or 0x77 (UNCONFIRMED, set `environment.bme680_address`). Gas heater unused |
| Camera | USB or CSI | — | — | — | V1 (USB) / owned (CSI) | `camera.backend` selects |
| Motor node | USB | — | — | — | V1 | `/dev/serial/by-id/usb-Arduino…0043…` (Uno R3) per V1 `.env` |
| Sensor node | USB | — | — | — | V1 | `/dev/serial/by-id/usb-1a86_USB_Serial…` (CH340) per V1 `.env` |

## 2. Motor node — Arduino Uno R3 (5 V logic)

| Signal | Pin | Dir | Source | Notes |
|---|---|---|---|---|
| Stepper driver CW (step pulses) | D8 | out | NEW, UNCONFIRMED | 1-pulse mode. Pulses from `tone()` on Timer2 |
| Stepper driver CCW (direction) | D7 | out | NEW, UNCONFIRMED | forward level set by `conveyor.fwd_dir_high` |
| Stepper driver HOLD OFF | D5 | out | NEW, UNCONFIRMED | high releases the motor; used only after a stop |
| Chute servo signal | D9 | out | in use (`pins.pi.chute_servo = -1`) | 5 V pulses, 544–2400 µs = 0–180°. Servo **+** from its own 5.3 V supply, servo **GND** joined to the Uno GND. FRESH 90° (home), REVIEW 120°, SPOILED 60° |
| Light relay IN | D6 | out | NEW | relay board polarity UNCONFIRMED (most cheap boards are active-LOW) |
| ESTOP_SENSE (optional) | D11 | in, pull-up | NEW | second auxiliary contact, so the node refuses motion locally |
| Status LED | D13 | out | NEW | heartbeat blink pattern |

## 3. Sensor node — CH340 Arduino-compatible (5 V logic)

| Signal | Pin | Source | Notes |
|---|---|---|---|
| MQ-137 AO | A0 | CHANGED | no ADS1115 fitted (user, 2026-11-06). 64-read average. Module RL UNCONFIRMED (V1 assumed 10 kΩ) |
| TGS2603 VRL | A1 | NEW, UNCONFIRMED | bare sensor or module? The bare sensor needs an external RL and a 5 V heater per the Figaro datasheet |
| Fan relay IN | D7 | NEW | polarity UNCONFIRMED |
| MQ-3/5/9/135 | — | removed | A0–A3 now free |

## 4. Power (full plan: WIRING_AND_POWER.md; one 24 V 3 A supply + 3 buck converters)

| Load | Supply | Notes |
|---|---|---|
| Belt motor: Autonics A6K-G264 (2-phase unipolar, 56 mm, 1.8°, 0.57 N·m, 2.0 A/phase) | via stepper driver | if the driver is the MD2U-MD20 (photo label unreadable, UNCONFIRMED): 24-35 VDC, RUN current 0.5-2.0 A, 5 V logic inputs, set 1-pulse mode and RUN current ≤ 2.0 A |
| Chute servo | separate 5–6 V buck, ≥ stall current | never from the Uno 5 V pin. Shares ground with the Uno |
| MQ-137 + TGS2603 heaters | separate regulated 5 V | heater current per datasheets. Do not take it from the Arduino USB 5 V |
| Light, fan | per their ratings, switched by relay contacts | the contact rating must exceed the load current |
| Pi | official 5.1 V 3 A PSU | |

Grounding: there is one star point at the DC distribution. Motor and servo returns go straight to it and never through the Arduino GND pins. Sensor analog ground goes back to the sensor Arduino GND.

## 5. Decisions needed from the user before firmware is flashed

1. Stepper driver model (read the label), and which Arduino pins its CW, CCW and HOLD OFF inputs use.
2. Relay board: number of channels, coil voltage, active-LOW or active-HIGH.
3. ~~Is the ADS1115 still fitted?~~ Answered 2026-11-06: no, sensors use A0/A1. An ADS1115 can be added later by changing `voc.sensors.*.adc`.
4. TGS2603: a bare sensor or a module? RL value?
5. IR obstacle modules: exact model, and do they work reliably at 3.3 V with the fillet and belt colours used?
6. Is there an E-STOP button? Does it physically cut motor power?
7. Servo model, and is there space for an exit IR sensor?

## Chute servo (changed 2026-11-27)

| Signal | Pin | Dir | Status | Notes |
|---|---|---|---|---|
| Chute servo signal (alternative) | Pi **GPIO18** (physical pin 12) | out | not in use | hardware PWM, only if `pins.pi.chute_servo = 18` and `dtoverlay=pwm,pin=18,func=2` is in `/boot/firmware/config.txt`. Servo **GND** joined to a Pi GND. Never power the servo from the Pi 5 V pin |

The servo is driven by the motor node (D9). Both the node (`chute_not_ready`) and the Pi refuse to run the belt until a chute move has had its travel time.

