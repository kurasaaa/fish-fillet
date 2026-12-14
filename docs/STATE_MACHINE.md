# State Machine — V2

Owner: the Pi (`fishline/machine.py`). The machine is tick-driven: no `sleep()` calls, timers use an injected clock so the simulator can run it in virtual time. **One fillet in the system at a time**, as in V1, enforced by the ENTRY re-arm rule plus unexpected-edge detection. Older ESP32 version: `superseded/STATE_MACHINE_standalone_esp32.md`.

## 1. Diagram

```
BOOT → SELF_TEST ──fail──► FAULT
          │ok
          ▼
     IDLE_READY ◄──────────────────────────── CYCLE_COMPLETE ◄── RETURN_TO_HOME
          │ENTRY_IR debounced + entry armed                              ▲
          ▼                                                              │
   FILLET_DETECTED (new cycle ID, safety hold) → MOVE_TO_CAMERA → CAMERA_LIGHT_ON → CAMERA_SETTLE
     → CAPTURE_IMAGE → CNN_INFERENCE → CAMERA_RESULT_VALIDATION → MOVE_TO_VOC
     → VOC_PRE_PURGE → VOC_SENSOR_STABILIZE → VOC_SAMPLE → VOC_POST_PURGE → VOC_RESULT_VALIDATION
     → DECISION_FUSION → MOVE_TO_SORT_POSITION (chute) → SORT_DISCHARGE (belt) → VERIFY_SORT ──┘

  any state ──timeout / NAK / HB lost / unexpected IR edge──► FAULT (latched per catalogue)
  any state ──ESTOP_STATUS = stopped──► EMERGENCY_STOP ──released + operator reset──► SELF_TEST
```

A CNN or VOC *result* problem is not a machine fault. The fillet still completes the cycle and goes to **REVIEW**, with the reason recorded. FAULT is only for problems where the machine itself cannot continue safely (motion, communications, configuration, E-STOP).

## 2. Transitions (all times PROVISIONAL → `machine_config.toml`)

| State | Entry action | Success → | Expected feedback | Timeout → fault | Event status |
|---|---|---|---|---|---|
| BOOT | load + validate config | SELF_TEST | config valid | invalid → `CFG-001` | — |
| SELF_TEST | HELLO both nodes, cfg hash, camera open, model load, BME680 read, chute always commanded to REVIEW, E-STOP released, sensors warmed | IDLE_READY | all checks pass | per check | `DATA_RECEIVED` / `FAILED` |
| IDLE_READY | belt stop, light off, fan idle, chute REVIEW | FILLET_DETECTED | ENTRY_IR LOW ≥ debounce, armed | — | — |
| FILLET_DETECTED | allocate cycle ID, open record (INCOMPLETE), safety hold `entry_hold_s` | MOVE_TO_CAMERA | ENTRY still blocked or travelled | — | `REQUESTED` |
| MOVE_TO_CAMERA | `BELT FWD` | CAMERA_LIGHT_ON (after CNN_IR + centering run, then `BELT STOP`) | ACK + CNN_IR | `checkpoint_timeout_s` → `MOT-001` | `COMMAND_SENT` → `POSITION_FEEDBACK_OK` |
| CAMERA_LIGHT_ON | `LIGHT ON` | CAMERA_SETTLE | ACK | `ack_timeout_ms` → `REL-002` | `COMMAND_SENT` (no current sense) |
| CAMERA_SETTLE | wait `light_settle_s` | CAPTURE_IMAGE | — | — | — |
| CAPTURE_IMAGE | worker `capture{cycle_id}` | CNN_INFERENCE | frame + brightness/blur/blank checks pass | `capture_timeout_s` → retry ≤ N, then result `CAM-002` → REVIEW path | `DATA_RECEIVED` |
| CNN_INFERENCE | worker `infer` | CAMERA_RESULT_VALIDATION | class, conf, duration | `inference_timeout_s` → `CNN-003` → REVIEW path | `DATA_RECEIVED` |
| CAMERA_RESULT_VALIDATION | light off; label in map, conf ≥ τ, domain check, anomaly scan if fresh | MOVE_TO_VOC | — | — | `VERIFIED` / `UNVERIFIED` |
| MOVE_TO_VOC | `BELT FWD` | VOC_PRE_PURGE (after VOC_IR + centering, stop) | VOC_IR; **CNN_IR must not re-trip** | → `MOT-001`; unexpected CNN_IR → `TRK-001` | `POSITION_FEEDBACK_OK` |
| VOC_PRE_PURGE | `FAN ON` `pre_purge_s` | VOC_SENSOR_STABILIZE | ACK | → `FAN-002` | `COMMAND_SENT` |
| VOC_SENSOR_STABILIZE | `FAN OFF` (or `fan_during_sample`), baseline window | VOC_SAMPLE | samples arrive | `sample_timeout_s` → `VOC-003` | `DATA_RECEIVED` |
| VOC_SAMPLE | `SAMPLE n, interval` | VOC_POST_PURGE | n raw samples tagged with seq | → `VOC-003` | `DATA_RECEIVED` |
| VOC_POST_PURGE | `FAN ON` `post_purge_s` (overlaps sorting) | VOC_RESULT_VALIDATION | ACK | → `FAN-002` | `COMMAND_SENT` |
| VOC_RESULT_VALIDATION | per-sensor checks: open/short/saturated/stuck/stale; features | DECISION_FUSION | ≥ `min_valid_sensors` | — | `VERIFIED` / `UNVERIFIED` |
| DECISION_FUSION | `fusion.decide()` → FRESH / SPOILED / REVIEW + reason | MOVE_TO_SORT_POSITION | — | — | — |
| MOVE_TO_SORT_POSITION | belt must be stopped; `CHUTE <target>` | SORT_DISCHARGE | `chute.travel_ms` passed (no position sensor) | no report within `chute.travel_ms` + 1 s → `ACT-001` (latched) | `UNVERIFIED`, cycle `chute_feedback = COMMAND_SENT_UNVERIFIED` |
| SORT_DISCHARGE | `BELT FWD` for `discharge_s` | VERIFY_SORT | EXIT_IR edge if fitted | → `MOT-002` | `COMMAND_SENT` |
| VERIFY_SORT | `BELT STOP`; check exit edge + VOC_IR clear | RETURN_TO_HOME | exit IR (optional) | — | `VERIFIED` or `UNVERIFIED` |
| RETURN_TO_HOME | `CHUTE FRESH` (home), fan idle | CYCLE_COMPLETE | `chute.travel_ms` passed | → `ACT-001` | `UNVERIFIED` |
| CYCLE_COMPLETE | finalise record, counts, disarm ENTRY until clear `rearm_clear_s` | IDLE_READY | — | — | — |
| FAULT | safe outputs (§3), record → FAILED | SELF_TEST after **ack + reset** with preconditions met | — | — | `FAILED` |
| EMERGENCY_STOP | BELT STOP only (re-sent until ACKed); chute servo holds; light and fan untouched (their firmware auto-off timers still run); `running` cleared; the fillet in progress is saved as `ABORTED` and not counted in any bin or as FAILED; further presses ignored while latched | SELF_TEST after release + one Reset tap (no separate acknowledge, not counted toward `faults.max_resets_per_hour`); belt waits for **Start line** | — | — | — |

## 3. Safe states

| Output | Safe state | Why |
|---|---|---|
| Belt | stopped (no step pulses) | no motion |
| Chute servo | **hold its current position** (not limp, not homed) | swinging the chute into a fillet that is part-way in would cause a jam. It is homed only after an operator reset, with the belt stopped |
| Light | off | heat; no use while idle |
| Fan | `fault_fan_state` (default off) | a purge fan has no reason to run after a fault |
| Node, Pi heartbeat lost | belt stop, relays safe, servo hold, `HB_LOST` | the node acts on its own |
| Node reset / brownout | boots with everything safe and waits for `HELLO`. The Pi sees the new boot ID → aborts the cycle (`COM-003`) → fillet must be removed by hand | the position of a part-way cycle cannot be trusted |

## 4. Rules that prevent mixing up fillets

- A cycle ID is allocated on ENTRY. Every worker request, VOC sample and command carries it, and replies for any other ID are discarded and logged as `COM-004`.
- VOC samples count only if their node timestamp falls after `VOC_SAMPLE` was ACKed. Older samples are stale.
- An IR edge at a station other than the expected one during a transfer raises `TRK-001` (FAULT, belt stopped, operator clears the belt).
- ENTRY re-arms only after it has been clear for `rearm_clear_s`.
- After any FAULT the in-flight cycle closes as `FAILED`. Its outcome becomes `INSPECTION_FAILED` if the fillet had not yet been discharged. Its data is never moved over to the next fillet.
- After every centering stop the station IR must still be blocked. If it isn't, `TRK-003` is raised and that station's data is marked invalid, so a VOC sample taken next to the fillet instead of over it cannot become a verdict.
- Late vision replies (e.g. an inference that finished after its timeout) carry the old cycle ID and are discarded (`COM-004`).

## 5. As-built notes

- The node heartbeat watchdog arms on the first `HB`, not on `HELLO`, so one node cannot trip while the Pi is still waiting for the other node's handshake.
- The E-STOP status input is read first on every tick, before dashboard commands, tests and the sequence, in every state except BOOT (so the config check runs first) and EMERGENCY_STOP (already latched). A press during FAULT moves the line to EMERGENCY_STOP. Reset re-checks it and is refused while the button is held. This is a software stop only: the button must also cut stepper-driver and servo power in hardware.
