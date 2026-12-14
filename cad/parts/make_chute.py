"""
3D-printable swivel chute for the servo sorter (docs/MECHANICAL_DESIGN.md §8).
Two parts so the slide angle can be changed by reprinting only the small wedge:
  chute_trough.stl      U-trough, 150 mm inside width, prints floor-down
  chute_wedge_<deg>.stl adapter: flat bottom on the servo horn, top face at <deg>
Run headless:
  "C:\\Users\\victo\\AppData\\Local\\Programs\\FreeCAD 1.1\\bin\\freecadcmd.exe" cad/parts/make_chute.py
Units mm. PROVISIONAL until fillet friction (M-04) and horn size are measured.
"""
import math
import os

import FreeCAD as App
import MeshPart
import Part

W_IN = 150        # inside width (user spec, 15 cm)
L = 250           # trough length; needs a >= 256 mm bed (set 210 for a 220 mm bed)
H = 50            # side height (MECHANICAL_DESIGN §8)
T = 3             # wall / floor thickness
WEDGE_W, WEDGE_S, WEDGE_A, WEDGE_H0 = 60, 80, 10, 8   # width, length along slope, start from top end, min thickness
HORN_D, HORN_DEPTH = 26, 2.5   # UNCONFIRMED: measure the DS3218 round horn, pocket = horn Ø + 0.5
SCREW_ACCESS_D = 7             # screwdriver access to the horn centre screw
BOLT_S = (WEDGE_A + 15, WEDGE_A + WEDGE_S - 15)   # bolt rows along slope
BOLT_Y = (-20, 20)
ANGLES = (35, 40, 45, 60)      # wedges to export; 40 is the recommended start

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports", "chute")
os.makedirs(OUT, exist_ok=True)
V = App.Vector
WO = W_IN + 2 * T


def bolt_holes(d, z0, z1):
    return [Part.makeCylinder(d / 2, z1 - z0, V(s, y, z0)) for s in BOLT_S for y in BOLT_Y]


def trough():
    body = Part.makeBox(L, WO, H, V(0, -WO / 2, 0))
    body = body.cut(Part.makeBox(L - T + 1, W_IN, H, V(T, -W_IN / 2, T)))   # open at the low end
    for c in bolt_holes(4.4, -1, T + 1):                                   # M4 flat-head clearance
        body = body.cut(c)
    for s in BOLT_S:
        for y in BOLT_Y:                                                  # countersink, flush floor
            body = body.cut(Part.makeCone(2.2, 4.2, 2.01, V(s, y, T - 2)))
    return body


def wedge(deg):
    th = math.radians(deg)
    c, s = math.cos(th), math.sin(th)
    a, b = WEDGE_A, WEDGE_A + WEDGE_S
    zb = -b * s - WEDGE_H0
    pts = [V(a * c, 0, -a * s), V(b * c, 0, -b * s), V(b * c, 0, zb), V(a * c, 0, zb), V(a * c, 0, -a * s)]
    body = Part.Face(Part.makePolygon(pts)).extrude(V(0, WEDGE_W, 0))
    body.translate(V(0, -WEDGE_W / 2, 0))
    rot = App.Placement(V(0, 0, 0), App.Rotation(V(0, 1, 0), deg))   # trough frame -> world (x tips down)
    for h in bolt_holes(3.3, -40, 0):                                  # M4 self-tap pilots, square to slope
        body = body.cut(h.transformGeometry(rot.toMatrix()))
    xa = (a + WEDGE_S / 2) * c                                         # swivel axis, vertical
    body = body.cut(Part.makeCylinder(HORN_D / 2, HORN_DEPTH, V(xa, 0, zb)))
    body = body.cut(Part.makeCylinder(SCREW_ACCESS_D / 2, -zb + 1, V(xa, 0, zb)))
    return body, xa, zb, rot


def save(shape, name):
    mesh = MeshPart.meshFromShape(Shape=shape, LinearDeflection=0.05, AngularDeflection=0.2)
    mesh.write(os.path.join(OUT, name + ".stl"))


tr = trough()
assert tr.isValid() and tr.Volume > 0
save(tr, "chute_trough")
for deg in ANGLES:
    wg, xa, zb, rot = wedge(deg)
    placed = tr.transformGeometry(rot.toMatrix())
    assert wg.isValid() and wg.Volume > 0, deg
    assert placed.common(wg).Volume < 0.01, f"wedge {deg} intersects trough"
    th = math.radians(deg)
    reach = L * math.cos(th) - xa          # axis -> outlet lip, horizontal
    gap = 2 * reach * math.sin(math.radians(30))   # outlet spacing for the 60 deg servo steps (30/90/150)
    print(f"{deg:2d} deg: drop {L * math.sin(th):5.0f} mm, axis->outlet {reach:4.0f} mm, "
          f"outlet spacing {gap:4.0f} mm (chute {WO} mm wide), wedge height {-zb:4.0f} mm, "
          f"slides if fillet friction mu < {math.tan(th):.2f}")
    flat = wg.copy()
    flat.translate(V(-xa, 0, -zb))         # horn face on the bed at z = 0
    save(flat, f"chute_wedge_{deg}")
    Part.makeCompound([placed, wg]).exportStep(os.path.join(OUT, f"chute_assembly_{deg}.step"))
print("wrote", OUT)
