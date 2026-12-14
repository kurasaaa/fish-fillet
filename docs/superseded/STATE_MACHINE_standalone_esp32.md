# Operating State Machine

Status: **Phase 1, revision 2 — PROVISIONAL timeouts.** Positions use the belt coordinate x (mm from tail pulley centre) in [MECHANICAL_DESIGN.md](MECHANICAL_DESIGN.md) §2. Requirement IDs: [SYSTEM_REQUIREMENTS.md](SYSTEM_REQUIREMENTS.md). Rev 2 changes: ESP32 controller, Pi 4B supervisor, no S2 or outlet sensors (D-15), position microswitches on the chute (D-18), species profiles (D-23).

## 1. Ownership

- The **Pi 4B supervisor** runs the cycle state machine below.
- The **ESP32 controller** executes motion/actuator commands, checks every sensor event against position windows, and enforces the rules in §5 by itself. It never waits on inference.
- Mode: **single fillet in machine** (D-01, Q-05 UNCONFIRMED).

## 2. Diagram

```mermaid
stateDiagram-v2
  [*] --> INITIALIZING
  INITIALIZING --> READY: checks pass, profile loaded, VOC baseline stable
  INITIALIZING --> FAULT: critical check fails / timeout
  READY --> READY: operator selects species profile (machine empty)
  READY --> DETECTING_FILLET: CYCLE START pressed
  DETECTING_FILLET --> READY: no S1 edge within 700 mm (NO_FILLET warning)
  DETECTING_FILLET --> CAMERA_POSITIONING: S1 leading edge, ID created
  CAMERA_POSITIONING --> IMAGE_CAPTURE: stopped at camera, settled
  IMAGE_CAPTURE --> CNN_INFERENCE: image valid
  IMAGE_CAPTURE --> TRANSFER_TO_VOC: invalid after retries (CNN=INVALID)
  CNN_INFERENCE --> TRANSFER_TO_VOC: result or timeout stored, VOC baseline ready
  TRANSFER_TO_VOC --> VOC_MEASUREMENT: stopped in tunnel, travel check OK
  VOC_MEASUREMENT --> DECISION: VALID or INVALID result stored
  DECISION --> POSITION_FOR_SORTING: FRESH / SPOILED / UNCERTAIN(_UNVALIDATED) / DEFECT_HOLD
  POSITION_FOR_SORTING --> SORTING: position switch confirmed
  SORTING --> VERIFYING_OUTPUT: S3 block then clear in window
  VERIFYING_OUTPUT --> CYCLE_COMPLETE: switch held, S3 clear, no unexpected events
  CYCLE_COMPLETE --> READY: record written, chute home, ID released
  CAMERA_POSITIONING --> FAULT
  TRANSFER_TO_VOC --> FAULT
  POSITION_FOR_SORTING --> FAULT
  SORTING --> FAULT
  VERIFYING_OUTPUT --> FAULT
  FAULT --> INITIALIZING: operator clears cause, confirms machine empty
  note right of FAULT: Any state -> FAULT on E-stop, link loss, controller reset, slip/jam, unexpected object
```

## 3. State definitions

All timeouts PROVISIONAL. "Travel" = commanded step count, cross-checked against idler slot pulses (mismatch > 5 % or > 15 mm → `F_SLIP`). VOC timings come from the active species profile.

| State | Entry condition | Actions | Success → | Timeout | Failure behaviour |
|---|---|---|---|---|---|
| INITIALIZING | Power-up or FAULT recovery | Open serial with DTR/RTS inactive; link + firmware version check; read sensors (S1, S3 must be clear); home chute to REJECT (REJECT switch made, others open); camera open, lock exposure/WB/focus, reference-card check; capture an empty-belt frame and calibrate the belt colour for the defect scan; load active profile and its models, one warm-up inference; VOC heaters on, fan purge, wait for baseline stability | READY | 60 min (MOS warm-up; PROVISIONAL, M-09) | FAULT with code (`F_CAM_INIT`, `F_MODEL_LOAD`, `F_CHUTE_HOME`, `F_SENSOR_BLOCKED`, `F_VOC_BASELINE`, `F_LINK`) |
| READY | Init done or cycle complete; no open record; VOC baseline OK | UI shows LOAD, belt stopped; species profile may be changed here only (FR-19); UI shows profile name and VALIDATED/UNVALIDATED | DETECTING_FILLET on CYCLE START | none | E-stop / link → FAULT |
| DETECTING_FILLET | CYCLE START | Belt forward at profile speed | S1 leading edge → create ID, latch step count | 700 mm travel without S1 | Stop, READY with `W_NO_FILLET` (not a fault) |
| CAMERA_POSITIONING | ID created | Run to S1 trailing edge; length L; move remaining 300 − L/2 mm (centre to x = 700); settle 0.5 s | IMAGE_CAPTURE | Trailing edge not seen within 320 mm | `F_OVERLENGTH` (touching fillets / jam), `F_UNDERSIZE` (L < 60 mm), `F_SLIP`. L outside the **profile** limits is not a fault: the record is flagged `SIZE_OUT_OF_PROFILE` → outcome UNCERTAIN |
| IMAGE_CAPTURE | `AT_CAMERA(id)`, belt holding | Capture; validate exposure (reference card), exactly one fillet fully in FOV and centred (YOLO detector or segmentation) | CNN_INFERENCE | 3 s; 2 retries | CNN = INVALID(reason); continue so the fillet is cleared to REJECT |
| CNN_INFERENCE | Valid image bound to ID | Profile's classifier; store class, confidence, model id, image hash; then the defect scan on the same image ([CNN_AND_VOC_FUSION.md](CNN_AND_VOC_FUSION.md) §2.1), storing its verdict, spot count and area | TRANSFER_TO_VOC when both are stored **and** VOC baseline ready | 5 s hard for classifier + scan (target p95 ≤ 2 s, G1) | CNN = TIMEOUT; outcome forced UNCERTAIN. A scan failure is stored as `invalid_input:<reason>` and does not stop the cycle; DECISION makes it UNCERTAIN |
| TRANSFER_TO_VOC | CNN entry stored | Move exactly 450 mm (centre to x = 1150); slot-pulse count must match | VOC_MEASUREMENT | 6 s | `F_SLIP` / `F_JAM`. Without S2 the fillet's presence in the tunnel is not sensed (D-15); a fillet that slipped on the belt is caught at the S3 window |
| VOC_MEASUREMENT | Fillet in tunnel; purge baseline < 120 s old | Fan off; exposure for profile `equilibrate_s + sample_s`; stream ADS1115 + AHT20; fan on (purge continues in background); features + validity checks ([CNN_AND_VOC_FUSION.md](CNN_AND_VOC_FUSION.md) §4) | DECISION with VALID features or INVALID(reason) | sample time + 20 s | VOC = INVALID(reason); no substitution |
| DECISION | CNN and VOC entries for **this ID**, timestamps after this ID's station arrival | Apply profile's policy (`rule_v0`); UNVALIDATED profile → `UNCERTAIN_UNVALIDATED`; store policy + profile version/hash | POSITION_FOR_SORTING | 1 s | UNCERTAIN |
| POSITION_FOR_SORTING | Outcome stored | S3 clear; command servo to outlet (FRESH −40°, REJECT 0°, SPOILED +40°); wait for that position's switch, others open | SORTING | 1.5 s, 1 retry | `F_ACTUATOR`. Belt stays stopped; fillet stays in tunnel (safe) |
| SORTING | Switch confirmed; ESP32 holds `SORT(id, token, outlet)` (accepted once per token) | Belt runs; switch must stay made throughout; S3 block expected at travel 280 − L/2 and clear at 280 + L/2 (± 20 mm) | VERIFYING_OUTPUT on S3 clear + 50 mm | 6 s | Switch lost → stop belt, `F_ACTUATOR`; S3 out of window → `F_TRACKING` |
| VERIFYING_OUTPUT | Fillet left belt | Hold 2 s for the fillet to slide out; switch still made; no S1/S3 activity. Sort result recorded as **INFERRED** (no outlet sensors) | CYCLE_COMPLETE | 2 s | Switch lost during hold → `F_SORT_UNCERTAIN` (record marked) |
| CYCLE_COMPLETE | Hold done | Append record (JSON Lines, fsync); chute → REJECT, REJECT switch confirmed; release ID | READY | 2 s | Write failure → `F_STORAGE`; chute home fail → `F_CHUTE_HOME` |
| FAULT | Any failure, E-stop, link loss, controller reset, unexpected event | ESP32: belt stop + hold (if powered), chute → REJECT unless S3 blocked (then hold), latch code. Pi: mark open record ABORTED/TRACKING_LOST, show fault + recovery steps | INITIALIZING after recovery | — | — |

### Unexpected events (any state)

- S1 blocked while a record is open and no S1 event is expected → `F_UNEXPECTED_OBJECT` (second fillet loaded).
- S3 blocked outside SORTING → `F_UNEXPECTED_OBJECT`.
- A chute switch changes state while the chute is not commanded to move → `F_ACTUATOR`.
- E-stop opened → K1 removes motion power; ESP32 latches `F_ESTOP`.
- ESP32 boot message received while running → `F_CONTROLLER_RESET`.

## 4. Fillet-ID tracking strategy

1. **ID creation** only on an S1 leading edge in DETECTING_FILLET. Format `YYYYMMDDThhmmss-NNNNN` (persisted monotonic counter). The ESP32 assigns a 16-bit token; every message carries `(id, token, seq)`.
2. **Position tracking:** the ESP32 stores the fillet's leading/trailing-edge step counts and measured L. The only later independent position check is the **S3 window** (D-15); slot-pulse counting guards against belt slip in between. Out-of-window events fault; they never re-associate.
3. **Single fillet in machine** removes ambiguity between fillets; the S1/S3 checks catch slips, jams, dropped or added fillets.
4. **Duplicates:** S1 debounced (≥ 20 mm travel hysteresis); one capture per ID; `SORT` idempotent per token.
5. **Stale data:** CNN and VOC entries must carry this ID and timestamps after this ID's arrival events; VOC baseline < 120 s old.
6. **Fault recovery:** interrupted records are never resumed. Open records → `ABORTED`; operator removes every fillet from belt, tunnel and chute and confirms "machine empty"; system re-initialises (sensors clear). A removed fillet can be re-run as a **new** ID.
7. **Power loss / controller reset:** same as fault recovery (SR-06).

## 5. Rules enforced by the ESP32 regardless of the Pi

- No belt motion while the chute is moving or its target switch is not made.
- No chute motion while S3 is blocked.
- No `SORT` to FRESH or SPOILED without a decision message for the current token; default REJECT.
- Heartbeat loss > 500 ms → stop belt, chute → REJECT (if S3 clear), `F_LINK`.

**Interpretation to confirm (Q-07, UNCONFIRMED):** incomplete-data and unvalidated-profile fillets advance **only to REJECT/HOLD**, so the belt clears automatically. Alternative: stop with the fillet in the tunnel for manual removal.

## 6. Nominal timeline (single fillet, PROVISIONAL)

| Segment | Time (s) |
|---|---|
| Load position → camera (525 mm) | 3.8 |
| Settle + capture + inference budget | 2.7 |
| Transfer to VOC (450 mm) | 3.3 |
| VOC equilibrate + sample | 40.0 |
| Decision + chute move | 0.6 |
| Sort travel (conservative 650 mm) | 4.6 |
| Output hold | 2.0 |
| Purge not overlapped by next fillet's travel | 43.6 |
| **Cycle** | **≈ 100 s → ≈ 36 fillets/h** (USER-CONFIRMED acceptable) |

Derivation: [MECHANICAL_DESIGN.md](MECHANICAL_DESIGN.md) §5. VOC timings are guesses until M-09.
