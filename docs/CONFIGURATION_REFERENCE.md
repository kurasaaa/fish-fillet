# Configuration Reference — V2

There is one file, `config/machine_config.toml`. It is the only place where pins, timings and thresholds are set. A commented example (`machine_config.example.toml`) is committed. The local copy holds ports and secrets and is git-ignored.
Value tags: **V1** = carried over from the V1 `.env`/code; **PROV** = provisional, must be calibrated; **UNCONF** = hardware not confirmed.
At start-up the validator checks every rule in §3. One failure → `CFG-001 <key>: <reason>`, and the outputs stay safe.

## 1. Sections

The commented file [`config/machine_config.example.toml`](../config/machine_config.example.toml) is the reference. Every key has its unit, its source tag and a note there. This document deliberately does not copy it, so the two can't drift apart.

| Section | Holds |
|---|---|
| `[nodes.*]`, `[link]` | serial ports (V1 by-id paths), baud, heartbeat/ACK timing, retries |
| `[pins.pi]`, `[pins.motor_node]`, `[pins.sensor_node]` | every pin, IR polarity (`-1` = not fitted) |
| `[relays.light]`, `[relays.fan]` | **declared** active-LOW/HIGH, settle time, max-on, fan state on fault |
| `[conveyor]` | step rate, start rate, ramp, direction, entry hold, debounce, checkpoint timeout, centering run-ons, discharge run, belt run limit |
| `[chute]` | servo angles for FRESH/REVIEW/SPOILED, travel time, settle |
| `[camera]` | `backend = "usb"\|"csi"`, device, resolution, focus, capture timeout/retries, image-validity limits, save dir |
| `[model]` | model path, `labels` (the only class-order definition), input size, training camera, confidence threshold, timeouts |
| `[anomaly]` | defect-scan enable and V1 thresholds |
| `[voc]`, `[voc.sensors.*]` | warm-up, purge/stabilise/sample timing, min valid sensors, per-sensor ADC input, RL, validity limits, R0, ratio limits |
| `[environment]` | BME680 bus and address, valid ranges, stale time |
| `[fusion]` | `voc_mode`, disagreement and defect policy, camera-domain override |
| `[faults]`, `[logging]`, `[dashboard]` | reset limit, max cycle time, log/DB paths and rotation, web port and update rate |

## 2. Operator-editable keys (dashboard)

`relays.light.settle_s`, `conveyor.camera_centering_s`, `conveyor.voc_centering_s`, `conveyor.discharge_s`, `voc.*_s`, `voc.sample_count`, `model.confidence_threshold`, `fusion.voc_mode`, `fusion.disagreement`.
These are saved to `config/operator_overrides.json`, validated before saving, and applied at the next IDLE_READY. All other keys are engineering-only. Pins and node timings also require running `tools/gen_firmware_config.py` and reflashing. The dashboard says so, and CFG-002 enforces it.

## 3. Validation rules

Required keys present · pins unique within each device and legal for the board (Uno D2–D13 and A0–A5, excluding 0/1; Pi BCM 2–27) · `ena` must be a PWM pin that `Servo.h` does not disable (3/5/6/11 on the Uno) · every relay declares `active_low` · min < max in every range · timeouts > 0 · servo angles 0–180 and distinct · `labels` unique and containing `fresh` and `spoiled` · model file exists, with an input shape equal to `input_size` · `min_valid_sensors` ≤ number of enabled sensors · `checkpoint_timeout_s + centering` < `conveyor.max_belt_run_s` (the firmware's hard limit on one continuous run, carried over from V1's 30 s watchdog) · node config hash = generated hash.

## 4. Serial protocol v2 (as implemented: `fishline/protocol.py`, `fishline/hw/link.py`, `firmware/common/fishline_protocol.h`)

Frame: `$<seq>,<TYPE>[,arg…]*<XX>
`. `XX` is the XOR of the bytes between `$` and `*`, written as 2 hex digits. Frames with a bad checksum, or longer than 95 characters, are dropped. The Pi numbers its commands 1–65535. The node answers with the **same** number. The Pi re-sends an unanswered command with the same number up to `link.retries` times (`link.ack_timeout_ms` apart) and then reports `COM-002`. `seq 0` is reserved for `HB`/`ST`. Node events use the node's own counter.

| Pi → node | Node reply |
|---|---|
| `HELLO` | `HELLO,fw=<motor\|sensor>,ver=<v>,proto=2,cfg=<hash>,boot=<id>[,adc=ok\|fail\|internal]`. Resets the node's seq memory and heartbeat watchdog |
| `HB` (seq 0, every `link.heartbeat_ms`) | `ST,…` status (motor: `belt,chute,light,hb_lost,up,estop`; sensor: `fan,hb_lost,up,adc,sampling`). No reply once `hb_lost` is latched |
| `BELT,FWD[,<hz>]\|STOP` | `ACK,BELT` / `NAK,BELT,<chute_not_ready\|estop\|hb_lost\|bad_speed\|bad_arg>` |
| `CHUTE,<FRESH\|REVIEW\|SPOILED>,<angle 0-180>` (motor fw 3.1.0; the Pi owns the angles) | `ACK,CHUTE`, then `EVT,CHUTE,<pos>,<ms>,us=…` after `chute.travel_ms` / `NAK,CHUTE,<belt_running\|bad_arg\|hb_lost>` |
| `LIGHT,ON\|OFF`, `FAN,ON\|OFF` | `ACK` (relay commanded; no load feedback) |
| `SAMPLE,<n>,<interval_ms>,<token>` | `ACK`, then n × `S,<token>,<i>,<node_ms>,<mV ch0>,<mV ch1>…` (−1 = ADC did not answer), then `EVT,SAMPLE_DONE,<token>`. `NAK,busy` while sampling |

Unsolicited from a node: `EVT,BOOT,<id>` (EEPROM boot counter: a change means the node reset), `EVT,HB_LOST`, `EVT,BELT_LIMIT`, `EVT,LIGHT_LIMIT`.
Duplicate seq → the node re-sends its stored reply and does **not** act again. A lower seq (within 30000) → `NAK,<type>,out_of_order`, **except STOP/OFF commands, which always run** (idempotent: a re-sent safe-state command is never refused). `HELLO` puts the node's outputs into their safe state. Every `ST` frame carries `boot=<id>`, so a reboot is detected even if `EVT,BOOT` was lost. A frame from the Pi resets the node's heartbeat timer. The watchdog arms on the first `HB` (not on `HELLO`), so a node does not trip while the Pi is still waiting for the other node's handshake. Samples whose token is not the current one are discarded on the Pi (`COM-004`).
