"""
Builds editable FreeCAD models of the camera hood and VOC station from
cad/station_geometry.py and exports STEP. Run headless:
  "C:\\Users\\victo\\AppData\\Local\\Programs\\FreeCAD 1.1\\bin\\freecadcmd.exe" cad/parts/make_station_parts.py
Every part is a parametric Part::Box / Part::Cylinder (holes = Part::Cut), so
sizes can be edited in FreeCAD; re-running this script overwrites the files.
"""
import os
import sys

import FreeCAD as App
import Part

HERE = os.path.dirname(os.path.abspath(__file__))
CAD = os.path.dirname(HERE)
sys.path.insert(0, CAD)
import station_geometry as g  # noqa: E402


def _box(doc, name, lo, hi):
    o = doc.addObject("Part::Box", name)
    o.Length, o.Width, o.Height = hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]
    o.Placement.Base = App.Vector(*lo)
    return o


def _cut_tool(doc, name, cut):
    kind, a, b = cut
    if kind == "box":
        return _box(doc, name, a, b)
    # cylx: hole along x from a[0] to b[0], diameter b[1], centre (a[1], a[2])
    o = doc.addObject("Part::Cylinder", name)
    o.Radius, o.Height = b[1] / 2, b[0] - a[0]
    o.Placement = App.Placement(App.Vector(a[0], a[1], a[2]), App.Rotation(App.Vector(0, 1, 0), 90))
    return o


def build(parts, fcstd, step):
    doc = App.newDocument(os.path.splitext(os.path.basename(fcstd))[0])
    finals = []
    for name, kind, lo, hi, material, cuts in parts:
        if kind == "box":
            obj = _box(doc, name + ("_blank" if cuts else ""), lo, hi)
        else:
            obj = doc.addObject("Part::Cylinder", name)
            obj.Radius, obj.Height = hi[0] / 2, hi[2] - lo[2]
            obj.Placement.Base = App.Vector(*lo)
        for i, c in enumerate(cuts):
            cut = doc.addObject("Part::Cut", name if i == len(cuts) - 1 else f"{name}_cut{i}")
            cut.Base, cut.Tool = obj, _cut_tool(doc, f"{name}_hole{i}", c)
            obj = cut
        obj.Label2 = material            # shows as the description column in the tree
        finals.append(obj)
    doc.recompute()
    bad = [o.Name for o in finals if not o.Shape.isValid() or o.Shape.Volume <= 0]
    assert not bad, f"invalid shapes: {bad}"
    clashes = [(a.Name, b.Name) for i, a in enumerate(finals) for b in finals[i + 1:]
               if a.Shape.common(b.Shape).Volume > 0.01]
    assert not clashes, f"parts intersect: {clashes}"
    doc.saveAs(fcstd)
    Part.export(finals, step)
    App.closeDocument(doc.Name)
    print(f"wrote {fcstd} and {step} ({len(finals)} parts)")


exports = os.path.join(CAD, "exports")
os.makedirs(exports, exist_ok=True)
build(g.HOOD, os.path.join(HERE, "camera_hood.FCStd"), os.path.join(exports, "camera_hood.step"))
build(g.VOC, os.path.join(HERE, "voc_station.FCStd"), os.path.join(exports, "voc_station.step"))
