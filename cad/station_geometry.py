"""
Single source of geometry for the two station enclosures (camera hood, VOC
tunnel + sensor cell). Used by cad/parts/make_station_parts.py (FreeCAD
models) and cad/drawings/make_drawings.py (dimensioned drawings), so the
model and the drawings cannot disagree.

All values PROVISIONAL (docs/MECHANICAL_DESIGN.md §6-§7): belt width 200 mm is
assumed until measurement M-14. Units mm.
Station coordinates: x along the belt (flow +x), y across the belt,
z up; origin = belt top surface at the station centre.

Part tuple: (name, kind, lo, hi, material, cuts)
  kind "box": lo/hi = opposite corners (x, y, z)
  kind "cyl": lo = (cx, cy, z0), hi = (diameter, None, z1), axis vertical
  cuts: list of ("box", lo, hi) or ("cylx", (x0, cy, cz), (x1, d)) holes
"""

BELT_W = 200          # PROVISIONAL (M-14)

# ---------------- Camera hood (Station 1) ----------------
HOOD_L, HOOD_W, HOOD_H, HOOD_T = 440, 300, 380, 5     # outer; 5 mm coroplast
HOOD_OPEN_W, HOOD_OPEN_H = 220, 50                     # fillet passage in end walls
LENS_Z = 300                                           # standard lens; wide lens -> 158
DIFFUSER_Z = 340
LED_Z = 325

_hx, _hy, _t = HOOD_L / 2, HOOD_W / 2, HOOD_T
HOOD = [
    ("belt_reference", "box", (-300, -BELT_W / 2, -5), (300, BELT_W / 2, 0), "owned belt (reference only)", []),
    ("roof", "box", (-_hx, -_hy, HOOD_H - _t), (_hx, _hy, HOOD_H), "coroplast 5 mm", []),
    ("side_wall_front", "box", (-_hx, -_hy, 0), (_hx, -_hy + _t, HOOD_H - _t), "coroplast 5 mm", []),
    ("side_wall_rear", "box", (-_hx, _hy - _t, 0), (_hx, _hy, HOOD_H - _t), "coroplast 5 mm", []),
    ("end_wall_inlet", "box", (-_hx, -_hy + _t, 0), (-_hx + _t, _hy - _t, HOOD_H - _t), "coroplast 5 mm",
     [("box", (-_hx - 1, -HOOD_OPEN_W / 2, -1), (-_hx + _t + 1, HOOD_OPEN_W / 2, HOOD_OPEN_H))]),
    ("end_wall_outlet", "box", (_hx - _t, -_hy + _t, 0), (_hx, _hy - _t, HOOD_H - _t), "coroplast 5 mm",
     [("box", (_hx - _t - 1, -HOOD_OPEN_W / 2, -1), (_hx + 1, HOOD_OPEN_W / 2, HOOD_OPEN_H))]),
    ("curtain_inlet", "box", (-_hx - 2, -HOOD_OPEN_W / 2 - 5, 2), (-_hx, HOOD_OPEN_W / 2 + 5, HOOD_OPEN_H + 5),
     "blackout cloth", []),
    ("curtain_outlet", "box", (_hx, -HOOD_OPEN_W / 2 - 5, 2), (_hx + 2, HOOD_OPEN_W / 2 + 5, HOOD_OPEN_H + 5),
     "blackout cloth", []),
    ("diffuser", "box", (-_hx + _t, -_hy + _t, DIFFUSER_Z), (_hx - _t, _hy - _t, DIFFUSER_Z + 3), "white PP / opal acrylic 3 mm",
     [("box", (-20, -20, DIFFUSER_Z - 1), (20, 20, DIFFUSER_Z + 4))]),
    ("led_ledge_front", "box", (-200, -_hy + _t, LED_Z - 3), (200, -_hy + _t + 15, LED_Z), "white PP 3 mm", []),
    ("led_ledge_rear", "box", (-200, _hy - _t - 15, LED_Z - 3), (200, _hy - _t, LED_Z), "white PP 3 mm", []),
    ("led_strip_front", "box", (-200, -_hy + _t + 2, LED_Z), (200, -_hy + _t + 12, LED_Z + 2), "24 V LED strip (faces up)", []),
    ("led_strip_rear", "box", (-200, _hy - _t - 12, LED_Z), (200, _hy - _t - 2, LED_Z + 2), "24 V LED strip (faces up)", []),
    ("camera_post", "box", (-5, -5, 315), (5, 5, HOOD_H - _t), "Al flat bar 10x10", []),
    ("camera_plate", "box", (-20, -20, 312), (20, 20, 315), "Al plate 3 mm", []),
    ("camera_module3_noir", "box", (-12.5, -12, LENS_Z), (12.5, 12, 312), "Pi Camera Module 3 NoIR (owned)", []),
    ("lens_shroud", "box", (-30, -30, 293), (30, 30, 312), "printed / PP",
     [("box", (-27, -27, 292), (27, 27, 313))]),
    ("lens_window", "box", (-30, -30, 290), (30, 30, 293), "clear acrylic 3 mm", []),
    ("pi_box", "box", (-55, 50, HOOD_H), (55, 130, HOOD_H + 40), "splash box for Pi 4B", []),
]

# ---------------- VOC tunnel (Station 2) ----------------
TUN_L, TUN_IW, TUN_IH, TUN_T = 300, 220, 80, 3          # inside W x H; 3 mm PP
TUN_HOLE_L, TUN_HOLE_W = 60, 40                          # roof opening under the cell
_ty = TUN_IW / 2
TUNNEL = [
    ("belt_reference", "box", (-200, -BELT_W / 2, -5), (200, BELT_W / 2, 0), "owned belt (reference only)", []),
    ("side_wall_front", "box", (-TUN_L / 2, -_ty - TUN_T, 0), (TUN_L / 2, -_ty, TUN_IH), "food-safe PP 3 mm", []),
    ("side_wall_rear", "box", (-TUN_L / 2, _ty, 0), (TUN_L / 2, _ty + TUN_T, TUN_IH), "food-safe PP 3 mm", []),
    ("roof", "box", (-TUN_L / 2, -_ty - TUN_T, TUN_IH), (TUN_L / 2, _ty + TUN_T, TUN_IH + TUN_T), "food-safe PP 3 mm",
     [("box", (-TUN_HOLE_L / 2, -TUN_HOLE_W / 2, TUN_IH - 1), (TUN_HOLE_L / 2, TUN_HOLE_W / 2, TUN_IH + TUN_T + 1))]),
    ("curtain_inlet", "box", (-TUN_L / 2, -_ty, 2), (-TUN_L / 2 + 2, _ty, TUN_IH), "PVC strip curtain", []),
    ("curtain_outlet", "box", (TUN_L / 2 - 2, -_ty, 2), (TUN_L / 2, _ty, TUN_IH), "PVC strip curtain", []),
]

# ---------------- VOC sensor cell (on the tunnel roof) ----------------
CELL_IL, CELL_IW, CELL_IH, CELL_T = 120, 70, 55, 2       # inside; 2 mm aluminium
_z0 = TUN_IH + TUN_T                                     # cell floor sits on the tunnel roof
_ox, _oy = CELL_IL / 2 + CELL_T, CELL_IW / 2 + CELL_T
_zi = _z0 + CELL_T                                       # inside floor
_ztop = _zi + CELL_IH                                    # underside of lid
_fan_cz = _zi + CELL_IH / 2
CELL = [
    ("cell_body", "box", (-_ox, -_oy, _z0), (_ox, _oy, _ztop), "aluminium box 2 mm",
     [("box", (-CELL_IL / 2, -CELL_IW / 2, _zi), (CELL_IL / 2, CELL_IW / 2, _ztop + 1)),
      ("box", (-TUN_HOLE_L / 2, -TUN_HOLE_W / 2, _z0 - 1), (TUN_HOLE_L / 2, TUN_HOLE_W / 2, _zi + 1)),
      ("cylx", (CELL_IL / 2 - 1, 0, _fan_cz), (_ox + 1, 38))]),
    ("cell_lid", "box", (-_ox, -_oy, _ztop), (_ox, _oy, _ztop + CELL_T), "aluminium 2 mm", []),
    ("splash_mesh", "box", (-35, -25, _zi), (35, 25, _zi + 1), "stainless mesh (removable)", []),
    ("fan_40mm", "box", (_ox, -20, _fan_cz - 20), (_ox + 10, 20, _fan_cz + 20), "40 mm 5 V fan (blows out)", []),
    ("sensor_board", "box", (-45, -30, _ztop - 10), (45, 30, _ztop - 8), "perfboard: sockets + ADS1115", []),
    ("standoff_1", "cyl", (-40, -25, _ztop - 8), (5, None, _ztop), "M3 standoff", []),
    ("standoff_2", "cyl", (40, -25, _ztop - 8), (5, None, _ztop), "M3 standoff", []),
    ("standoff_3", "cyl", (-40, 25, _ztop - 8), (5, None, _ztop), "M3 standoff", []),
    ("standoff_4", "cyl", (40, 25, _ztop - 8), (5, None, _ztop), "M3 standoff", []),
    ("mq137", "cyl", (-15, 0, _ztop - 35), (20, None, _ztop - 10), "Winsen MQ-137 in socket (faces down)", []),
    ("tgs2603", "cyl", (20, 0, _ztop - 30), (9.2, None, _ztop - 10), "Figaro TGS2603 in socket (faces down)", []),
    ("aht20", "box", (-CELL_IL / 2, -12, _zi + 8), (-CELL_IL / 2 + 2, 12, _zi + 26), "AHT20 board (on wall, away from heaters)", []),
]
VOC = TUNNEL + CELL
