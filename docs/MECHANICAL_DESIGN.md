> **Chute switches removed 2026-11-06 (user decision).** The chute is open loop. Any microswitch below is superseded; see `HARDWARE_IO_MAP.md`.

# Mechanical Design — Initial Layout and Calculations

Status: **Phase 1, revision 2.** The conveyor is **USER-CONFIRMED (owned)** but its dimensions are unknown, so the rev-1 provisional geometry is kept (A-20) and every dimension is PROVISIONAL until measurement M-14 ([DESIGN_ASSUMPTIONS.md](DESIGN_ASSUMPTIONS.md) §3). No dimension here is a fabrication dimension.

## 1. Overall arrangement

- **Owned flat belt conveyor**, reused with its frame, belt, pulleys and bearings (D-21). Provisional: belt top 850 mm, centre distance 1500 mm, belt width 200 mm (usable 160 mm between side guides).
- New parts bolt onto the existing frame: motor mount, S1/S3 brackets, slotted disc + slot sensor on the idler shaft, camera hood, VOC tunnel + sensor cell, swivel chute + bins, guards, electrical enclosure.
- Product flows left → right; operator at the front; electrical enclosure on the rear, above belt level, with a drip roof (SR-04).
- If the measured conveyor differs, station x-positions scale by the rules in §2; the calculations in §4 are redone with measured pulley Ø and belt data.

## 2. Station layout (belt coordinate x, mm, from tail pulley centre)

| x (mm) | Item | Notes |
|---|---|---|
| 0 | Tail (idler) pulley, **slotted disc + slot sensor** | 20-slot disc: on Ø50, 7.85 mm per slot, 3.9 mm per edge (PCNT counts both edges) |
| 50–350 | Load zone | Operator places fillet centred ≈ x 175; CYCLE START and RESET buttons at front; LOAD/FAULT status on the Pi UI |
| 400 | **S1** M18 through-beam, ≤ 4 mm above belt | Detection + length |
| 480–920 | Camera hood (outer) | Blackout curtains at both ends (NoIR camera) |
| 700 | **Station 1 camera centre** | Camera 300 mm above belt |
| 1000–1300 | VOC tunnel, 300 mm long | Curtains both ends; sensor cell on roof centre |
| 1150 | **Station 2 VOC centre** | |
| 1430 | **S3** M18 through-beam | Fillet leaving belt |
| 1500 | Head (drive) pulley, NEMA 23 direct drive | Nip guard |
| 1500–1900 | Swivel chute + 3 outlet funnels + bins | REJECT is home |

Spacing rules (apply to measured conveyor): S1 → camera ≥ L_max/2 + 175 mm (fillet clears S1 before centring); camera → VOC = hood half-length + 80 mm gap + tunnel half-length; S3 ≥ 50 mm before the head-pulley tangent. Minimum centre distance for this layout ≈ 1450 mm; if the owned conveyor is shorter, the hood and tunnel shorten first (fillet envelope permitting), then the load zone.

## 3. Belt, pulleys, shafts (owned — check, do not design)

Items to measure and check (M-14): belt width, thickness, material and condition; pulley Ø, crown, face width; shaft Ø and fixing; bearing type; tensioning travel; slider bed or carrying rollers.

Check to repeat with measured values — shaft bending (rev-1 example, Ø15 stainless, 400 N assumed belt load at mid-span, 260 mm span): M = P·L/4 = 26 N·m; σ = 32M/(πd³) = 78.5 MPa (yield ≈ 205 MPa for 304, handbook, UNVERIFIED) → factor ≈ 2.6; δ = PL³/(48EI) = 0.31 mm. The owned shafts need the same check with real Ø, span and belt tension.

## 4. Conveyor drive calculation and motor choice

Inputs (PROVISIONAL, A-09..A-13): belt 2.0 kg/m² × 0.2 m × 3.157 m = 1.26 kg (upper run 0.63 kg); design load 3 × 0.40 kg = 1.2 kg (one fillet in practice; 3 allows future pipelining); μ_s = 0.5 (wet slider); lumped losses 3 N; v = 0.15 m/s; a = 0.5 m/s² (0 → v in 0.3 s; fillet no-slip limit μ_f·g = 0.3 × 9.81 = 2.9 m/s²); pulleys 2 × 0.6 kg solid cylinders → m_eq = 0.6 kg.

- Sliding friction F_s = 0.5 × (1.2 + 0.63) × 9.81 = **8.98 N**
- Acceleration F_a = (1.26 + 1.2 + 0.6) × 0.5 = **1.53 N**
- Total F = 8.98 + 3.0 + 1.53 = **13.51 N**; mechanical power P = F v = **2.03 W**

Drive torque depends on the **owned** drive pulley diameter D (T = F·D/2, n = 60 v / (πD)); service factor 2.0:

| Pulley Ø D (mm) | T at pulley (N·m) | Speed (rpm) | Design T ×2 (N·m) | Motor recommendation |
|---|---|---|---|---|
| 30 | 0.203 | 95.5 | 0.41 | NEMA 23, 56 mm |
| **50 (provisional)** | **0.338** | **57.3** | **0.68** | **NEMA 23, 56 mm** |
| 63 | 0.426 | 45.5 | 0.85 | NEMA 23, 56 mm (check curve) |
| 80 | 0.540 | 35.8 | 1.08 | NEMA 23, 76 mm |
| 100 | 0.676 | 28.6 | 1.35 | NEMA 23, 76 mm, or 2:1 GT2 reduction with 56 mm |

Service factor 2.0 basis: unmeasured friction and belt tension, wet static friction above kinetic, residue between cleanings, and a stepper should use ≤ ~50 % of its available torque at speed to avoid lost steps. Rotor inertia adds < 0.01 N·m (negligible).

**Selected (D-19, final after M-14):** NEMA 23 two-phase hybrid stepper, 56 mm body, ≈ 1.2 N·m holding-torque class, ≈ 2.8 A/phase, direct drive through a jaw coupling; DM542-class microstep driver at 24 V, 1/8 microstep (1600 steps/rev → 0.098 mm per microstep on Ø50; 1528 steps/s at 0.15 m/s). Requirement on the purchased motor: published pull-out torque ≥ design T at the operating speed on 24 V (M-11). All motor/driver figures UNVERIFIED until the seller's datasheet is checked. If the owned conveyor already has a usable gearmotor, D-19 is re-evaluated (Q-14).

## 5. Cycle-time estimate (PR-01)

Move time = distance / v + 0.3 s.

| Segment | Calculation | s |
|---|---|---|
| Load → camera | 0.525 / 0.15 + 0.3 | 3.80 |
| Settle, capture, inference budget | 0.5 + 0.2 + 2.0 | 2.70 |
| Transfer | 0.450 / 0.15 + 0.3 | 3.30 |
| VOC equilibrate + sample | 10 + 30 (A-16) | 40.0 |
| Decision + chute move | 0.1 + 0.5 | 0.60 |
| Sort (fillet fully past head pulley, 650 mm) | 0.650 / 0.15 + 0.3 | 4.63 |
| Output hold (no outlet sensors) | | 2.00 |
| **Active subtotal** | | **57.0** |
| Purge 60 s overlapped by sort + hold + next fillet's load/camera/transfer (16.4 s) | 60 − 16.4 | 43.6 |
| **Cycle** | | **≈ 100.6 s → ≈ 36 fillets/h** |

USER-CONFIRMED acceptable. VOC purge dominates; passive diffusion (D-17) may lengthen recovery — measure (M-09).

## 6. Camera station (Station 1)

| Item | Provisional design |
|---|---|
| Camera | **Raspberry Pi Camera Module 3 NoIR (owned)**, IMX708 12 MP, **no IR-cut filter**. Lens variant TBC (Q-13) |
| Optics (standard lens, HFOV 66° / VFOV 41°, DISTRIBUTOR) | WD ≥ 100 / tan 20.5° = 267 mm for 200 mm belt → WD **300 mm** → FOV **390 × 224 mm**; 11.8 px/mm full resolution |
| Optics (if wide lens, HFOV 102° / VFOV 67°, DISTRIBUTOR) | Same 390 mm FOV at WD = 195 / tan 51° = **158 mm**; more distortion — calibrate/undistort; hood height drops to ≈ 240 mm |
| Orientation | Overhead, optical axis vertical, long image axis along belt |
| Focus / exposure | Autofocus off, lens position fixed at calibration; manual exposure, gain, **fixed colour gains** (AWB off) |
| Lighting | 24 V high-CRI white LED strip on the hood ceiling perimeter, aimed **up** at a white diffuser (indirect, near-dome) to suppress glare on wet fish; DC drive, no PWM during capture. **No IR sources** in or near the hood |
| Hood | 440 L × 300 W × 380 H mm, reused board (coroplast/foam board, on hand — USER-CONFIRMED Q-19) with matte white interior, **opaque blackout curtains** both ends; fully closed to sunlight (NoIR) |
| Background | Belt colour per owned belt (blue preferred for contrast; if not, record and segment accordingly); colour/grey reference card on the side guide inside the FOV |
| Lens protection | Clear acrylic window between camera and product zone; wipe per shift |
| Trigger | Software capture after ESP32 reports `AT_CAMERA(id)` + 0.5 s settle (stepper holds) |
| Storage | PNG (or JPEG q95) `<inspection_id>.png`; path in record |
| Pi 4B location | Small splash-protected box on the hood roof; CSI cable as supplied with the camera (length TBC) |

Dataset and NoIR training rule: [CNN_AND_VOC_FUSION.md](CNN_AND_VOC_FUSION.md) §1.

## 7. VOC station (Station 2)

| Item | Provisional design |
|---|---|
| Tunnel | 300 L × 220 W × 80 H mm internal; food-safe PP sheet (or a modified PP container), lifts off for washing; PVC strip curtains both ends. No food-contact compliance claimed |
| Sensor cell | Aluminium box, inside ≥ 120 L × 70 W × 55 H mm (fits the 40 mm fan on an end wall; PROVISIONAL), on the tunnel roof centre over a 60 × 40 mm roof hole, opening into the tunnel through a stainless mesh splash barrier; holds TGS2603, MQ-137 (both in sockets), AHT20 |
| Purge | 40 mm 5 V fan on the cell outlet, ESP32-switched. Fan **off** during exposure (diffusion), **on** during purge (draws ambient air through tunnel and cell) |
| Electronics | ADS1115 + dividers on a small board inside the cell lid, I2C cable ≤ 0.5 m to the enclosure (PROVISIONAL, check I2C capacitance) |
| Heat | MQ-137 heater ≤ 950 mW (budget value) + TGS2603 ≈ 0.24 W warm the cell; AHT20 mounted away from the heaters so it reads sample air |
| Cleaning | Tunnel and curtains washed per shift; mesh removable; cell never wetted |
| Upgrade | Pumped sampling + 3-way valve + carbon zero-air if M-10 shows weak signal (optional, ≈ ₱2,000) |

## 8. Sorting mechanism — swivel chute

Geometry (D-08): U-chute 300 mm long × 150 mm wide × 50 mm sides in **HDPE/PP sheet** (D-21), inclined ≥ 35° (PROVISIONAL, M-04), rotating about a **vertical axis** through its inlet funnel under the head pulley. Positions **FRESH −40°, REJECT 0° (home), SPOILED +40°**. Outlet radius 300 cos 35° = 246 mm → outlets 168 mm apart. Hub turns in its own flanged bearing; the servo transmits torque only.

3D-printed version (2026-11-15): `cad/parts/make_chute.py` -> `cad/exports/chute/`. Trough 250 x 150 inside x 50 mm, plus a swappable wedge that sets the slide angle (35/40/45/60 deg exported; 40 recommended to start). 60 deg is not recommended: outlet spacing drops to ~100 mm, narrower than the 156 mm chute, so adjacent bins overlap.

Torque (conservative A-14: 0.6 kg, k = 0.12 m; HDPE chute ≈ 0.3 kg would halve inertia):
- I = 0.6 × 0.12² = 0.0086 kg·m²; 40° (0.698 rad) in 0.5 s, triangular profile → α = 4θ/t² = 11.2 rad/s² → T_acc = 0.097 N·m
- Friction 0.10 N·m → T = **0.197 N·m**; gravity ≈ 0 (vertical axis)
- Design factor **3.0** → **0.59 N·m (6.0 kg·cm)**

Actuator (D-18): **DS3218-class hobby servo**, metal gear, 4.8–6.8 V, stall ≈ 19 kg·cm at 5 V / 21.5 kg·cm at 6.8 V (single reseller listing, DISTRIBUTOR; **stall current not published** — budget 3 A, UNVERIFIED). At 6 V the design torque is ≈ 30 % of stall; hobby servos have no rated continuous torque, so ≤ ⅓ of stall is used as the acceptance rule. Supply 6.0 V from a dedicated buck behind K1.

Position confirmation: three sealed lever microswitches actuated by a cam on the chute hub, one per position (FRESH, REJECT, SPOILED). The target switch must be made and the other two open before the belt moves. Hobby servos give no feedback, so a stall or slip shows up only as "switch not reached in time" (`F_ACTUATOR`).

Interlocks: chute moves only with the belt stopped and S3 clear. Jam prevention: inlet funnel 250 mm wide (> belt), no steps between chute and outlet funnels, ≥ 35° slide. Without outlet sensors, a fillet stuck in the chute is not detected automatically (FR-15 limitation); the operator checks the chute at each LOAD prompt.

## 9. Hygiene, guarding, access

- Add-on product-contact parts (tunnel, chute, funnels, guides) are plastic and removable without tools. Plastics scratch and hold residue sooner than stainless; replace when scored. No compliance claim (SR-05).
- Nip guards at both pulleys; guard over chute pivot; motor and coupling covered.
- Cables run on the rear, above or beside — never below — the product path; drip roofs on the enclosure and VOC cell.
- Drip tray under the belt return run if the owned frame has none.

## 10. 3D assembly plan and CAD workflow

Tools (D-12): **FreeCAD 1.1.x** (parametric parts, Assembly workbench, TechDraw), **Blender 5.2.x** (renders, kinematic animation), **KiCad 10** (`kicad-cli` exports).

1. `cad/params.FCStd` master spreadsheet: every dimension tagged MEASURED / PROVISIONAL. The **owned conveyor** is modelled first from M-14 measurements and photos.
2. Add-on parts generated by FreeCAD Python scripts (`FreeCADCmd`, headless) → editable `.FCStd` in `cad/parts/`.
3. Purchased/owned parts: manufacturer STEP models where published (Pi 4B, camera, NEMA 23, servo envelope, sensors); otherwise envelope boxes marked PROVISIONAL.
4. Sub-assemblies: owned conveyor, camera station, VOC station, sorter, electrical enclosure, guards → `cad/assembly/`; interference check before release.
5. TechDraw: dimensioned layout, front/side/top, exploded view, enclosure + cable routing → `cad/drawings/`.
6. Exports (glTF, STEP) → `cad/exports/`.
7. Blender: scripted import; colours (frame grey, belt per owned belt, enclosure orange, Station 1 yellow, Station 2 green, outlets green/amber/red); the 8 required renders → `renders/stills/`; deterministic kinematic animation keyed to [STATE_MACHINE.md](STATE_MACHINE.md) §6 → `renders/animation/`.

**First CAD issued 2026-10-26 (PROVISIONAL):** station enclosures only. Geometry source `cad/station_geometry.py` → FreeCAD models `cad/parts/camera_hood.FCStd`, `cad/parts/voc_station.FCStd` (interference-checked), STEP in `cad/exports/`, dimensioned sheets 1–3 in `cad/drawings/` (PDF/PNG). Regenerate with `freecadcmd cad/parts/make_station_parts.py` and `python cad/drawings/make_drawings.py`.

Phase 3 starts after the user's review and gate G3 (M-02, M-03, M-04, M-14).
