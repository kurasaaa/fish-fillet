# Fault Diagnostics — V2

The catalogue will live as data in `fishline/faults.py`, and the dashboard shows the same text. Each fault names the **component**, what was **observed**, the **possible causes** and what to **check**. Without voltage or current sensing the system never claims a power loss as fact. The wording is always "possible loss of supply; verify…".

Severity: `INFO` · `WARNING` (cycle continues, fillet → REVIEW if its data was affected) · `ERROR` (cycle aborts, belt stopped, latched) · `CRITICAL` (motion inhibited, latched, needs reset with preconditions).
Reset: acknowledging and resetting are separate actions (exception: when the only active fault is ESTOP-001, one Reset tap acknowledges and resets, and does not count toward the per-hour reset limit). Reset is refused while the cause is still present (E-STOP pressed, node offline). There is a repeated-fault counter per code, and a reset becomes an engineering-only action after `faults.max_resets_per_hour`.

| Code | Sev | Component | Observed | Possible causes | Operator checks | Latched |
|---|---|---|---|---|---|---|
| CFG-001 | CRITICAL | Configuration | `<key>`: `<reason>` (missing, out of range, duplicate pin, inverted range, polarity not declared) | edited file, typo | fix the named key in `machine_config.toml` | yes |
| CFG-002 | CRITICAL | `<node>` firmware | config hash mismatch Pi `<a>` vs node `<b>` | firmware not reflashed after a config change | run `tools/gen_firmware_config.py`, reflash `<node>` | yes |
| COM-001 | CRITICAL | `<node>` serial link | no HELLO within `<t>` s on `<port>` | USB unplugged, wrong port, node unpowered, wrong firmware | cable, `ls /dev/serial/by-id`, node power LED | yes |
| COM-002 | ERROR | `<node>` serial link | no ACK for `<cmd>` seq `<n>` after `<k>` retries | link noise, node hung, baud mismatch | cable, reset node, check log for NAK reasons | yes |
| COM-003 | ERROR | `<node>` | node rebooted mid-cycle (boot id changed) | brownout, servo/motor current dip on a shared supply, loose USB | supply wiring, separate servo supply, common ground | yes |
| COM-004 | WARNING | protocol | duplicate / out-of-order / foreign-cycle message discarded | retransmit, late reply | none unless it repeats | no |
| COM-005 | CRITICAL | `<node>` | heartbeat lost; node stopped outputs itself | Pi process stalled, cable | restart service, check Pi load | yes |
| ESTOP-001 | CRITICAL | E-STOP | status input reads STOPPED | button pressed, **or open wire on the status contact** | release button, check status wiring | yes |
| CAM-001 | ERROR* | Camera (`usb`/`csi`) | camera not found / cannot open `<device>` | unplugged, wrong device, held by another process, ribbon loose (CSI) | cable/ribbon, `cnn_worker --list-cameras`, `libcamera-hello --list-cameras` | yes |
| CAM-002 | WARNING | Camera | capture timeout after `<n>` tries | USB bandwidth, frozen device | replug, check for other camera users | no (→ REVIEW) |
| CAM-003 | WARNING | Camera / light | image rejected: `<blank\|too dark\|overexposed\|blurred\|no fillet found>` (mean `<v>`, sharpness `<s>`) | light relay/lamp not on, lens dirty, fillet out of view, focus | lamp, lens, fillet placement, `light_settle_s` | no (→ REVIEW) |
| CNN-001 | CRITICAL | CNN model | load failed: `<error>` | wrong path, file missing/corrupt, TF/Keras version | `model.path`, file size/hash, runtime version | yes |
| CNN-002 | ERROR | CNN worker | worker exited (rc `<n>`), restarted `<k>`× | out of memory, TF crash | free memory, swap, check stderr tail | after max restarts |
| CNN-003 | WARNING | CNN | inference > `<t>` s | CPU throttling, thermal | Pi temperature, fan | no (→ REVIEW) |
| CNN-004 | WARNING | CNN | low confidence `<p>` < τ `<τ>`, or label outside map | ambiguous fillet, lighting differs from training | review image | no (→ REVIEW) |
| CNN-005 | WARNING | CNN / camera | camera `<backend>` ≠ model's training camera `<cam>` | backend switched | re-validate model on this camera | no (→ REVIEW) |
| VOC-001 | WARNING | `<MQ-137\|TGS2603>` | reading invalid: `<open (≈0 V)\|short/saturated (≈VDD)\|outside [min,max]>` | loose signal wire, missing heater supply, wrong ADS channel, damaged sensor | that sensor's VCC/heater, GND, signal, `adc_channel` | no |
| VOC-002 | WARNING | `<sensor>` | stuck: σ < `<x>` over `<n>` samples while the baseline changed | not warmed, signal disconnected but floating, ADC fault | warm-up time, raw samples, wiring | no |
| VOC-003 | WARNING | VOC sampling | incomplete: `<n>`/`<N>` samples | node busy/hung, link, timeout | sensor-node link, log | no (→ REVIEW) |
| VOC-004 | WARNING | VOC | fewer than `min_valid_sensors` valid | see VOC-001/002 for the named sensors | — | no (→ REVIEW) |
| VOC-005 | INFO→WARNING | VOC heaters | warm-up incomplete (`<m>` of `<M>` min since power-on) | started too soon | wait; the dashboard shows a countdown | no |
| ENV-001 | WARNING | BME680 | read failed / stale > `<t>` s / out of range | I2C wiring, configured address does not match the board | `i2cdetect -y 1` shows 76 or 77, SDA/SCL/3.3 V | no |
| FAN-001 | WARNING | VOC fan | fan feedback absent (only if a tach/current sense is fitted) | supply, relay, jammed fan | supply, relay output, connector | no |
| FAN-002 / REL-002 | ERROR | fan / light relay | no ACK for the relay command | sensor/motor node link | see COM-002 | yes |
| REL-001 | CRITICAL | relay `<ch>` | polarity not declared, or same pin as another output | config | `relays.<ch>.active_low` | yes |
| MOT-001 | ERROR | Belt | `<station>` IR not reached within `<t>` s after `BELT FWD` ACK | possible loss of motor supply, L298N fault, belt slip, jam, IR misaligned/dirty | motor supply and fuse, L298N LEDs, belt tension, obstruction, IR lens | yes |
| MOT-002 | ERROR | Belt discharge | exit IR not seen within `<t>` s (if fitted) | jam at the head pulley, chute blocked | chute and head pulley | yes |
| MOT-003 | ERROR | Belt | motor node refused `BELT <cmd>`: `<reason>` | interlock active (chute not confirmed, E-STOP sense), run-time limit | the named reason | yes |
| ACT-001 | CRITICAL | Chute servo command | `<target>` move did not finish within `<t>` ms + 1 s | program stalled, wrong travel time | look at the chute; check `chute.travel_ms` | yes |
| ACT-002 | CRITICAL | Chute servo signal (motor node D9, or Pi GPIO`<pin>`) | could not send the `<target>` position (`<detail>`) | motor node disconnected; with a Pi pin: GPIO used by another program, wrong `pins.pi.chute_servo` | check the motor node USB link; restart the program | yes |
| ACT-003 | CRITICAL | Chute | belt start or chute move blocked (`<detail>`) | chute not homed, earlier move unfinished, belt still reported running | reset so the chute homes; look at the chute | yes |

The chute has no position sensor, so a jam, a dead servo or a slipped horn raises **no fault**. The fillet simply lands in the wrong outlet (scenario F16).
| TRK-001 | ERROR | Tracking | unexpected `<sensor>` edge during `<state>` | second fillet on belt, fillet slid back, sensor glitch | clear the belt, load one fillet at a time | yes |
| TRK-002 | WARNING | Loading | fillet on ENTRY while the line is busy; belt waits | next fillet loaded too early | remove it; load after the cycle completes | no |
| TRK-003 | WARNING | Fillet positioning | fillet not on `<station>_IR` after the centering run → that station's data is marked invalid (VOC → REVIEW) | centering time wrong for the belt speed, fillet slipped | recalibrate `conveyor.*_centering_s` with a real fillet | no |
| SEQ-001 | ERROR | Inspection sequence | cycle exceeded `faults.max_cycle_s` in `<state>` | a step is hanging | see the preceding events | yes |
| OPS-001 | INFO | Dashboard | command `<cmd>` refused in state `<state>`: `<reason>` | — | — | no |

\* CAM-001 at self-test is CRITICAL (start-up is blocked). During a cycle the fillet goes to REVIEW and the line halts.
