"""
Dimensioned drawings (front / end / top / isometric + cut list) generated from
cad/station_geometry.py, the same data the FreeCAD models use.
  python cad/drawings/make_drawings.py
Writes PDF + PNG sheets next to this script.
"""
import math
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import station_geometry as g  # noqa: E402

COLORS = {"coroplast": "#d9d9d9", "blackout": "#333333", "PP": "#cfe8f7", "LED": "#ffd54f",
          "Al": "#b0bec5", "aluminium": "#b0bec5", "Camera": "#e57373", "acrylic": "#e0f7fa",
          "belt": "#5c6bc0", "Pi": "#a5d6a7", "PVC": "#90a4ae", "mesh": "#78909c", "fan": "#424242",
          "MQ-137": "#ef6c00", "TGS2603": "#fb8c00", "AHT20": "#8e24aa", "perfboard": "#66bb6a",
          "standoff": "#9e9e9e", "printed": "#bdbdbd"}
VIEWS = {"front": (0, 2), "end": (1, 2), "top": (0, 1)}     # axes shown (x/y/z index)


def _color(material):
    for key, c in COLORS.items():
        if key in material:
            return c
    return "#cccccc"


def _extent(part):
    name, kind, lo, hi, mat, cuts = part
    if kind == "box":
        return lo, hi
    r = hi[0] / 2
    return (lo[0] - r, lo[1] - r, lo[2]), (lo[0] + r, lo[1] + r, hi[2])


def _cut_extent(cut):
    kind, a, b = cut
    if kind == "box":
        return a, b
    r = b[1] / 2
    return (a[0], a[1] - r, a[2] - r), (b[0], a[1] + r, a[2] + r)


def _clipped_cuts(part):
    a, b = _extent(part)
    for c in part[5]:
        ca, cb = _cut_extent(c)
        yield c, [max(ca[k], a[k]) for k in range(3)], [min(cb[k], b[k]) for k in range(3)]


def draw_view(ax, parts, view, title, ghost=()):
    """Orthographic view. Parts named in `ghost` (walls nearest the viewer)
    are drawn as outlines only, last, so the parts behind them stay visible."""
    i, j = VIEWS[view]
    depth = {"front": lambda p: -_extent(p)[0][1],     # viewer at -y: far (+y) first
             "end": lambda p: -_extent(p)[0][0],       # viewer at -x: far (+x) first
             "top": lambda p: _extent(p)[1][2]}[view]  # viewer above: low first
    order = sorted(parts, key=lambda p: (p[0] in ghost, depth(p)))
    for p in order:
        name, kind, lo, hi, mat, cuts = p
        a, b = _extent(p)
        hollow = name in ghost
        fc = "none" if hollow else _color(mat)
        if kind == "cyl" and view == "top":
            ax.add_patch(Circle((lo[0], lo[1]), hi[0] / 2, fc=fc, ec="k", lw=0.6))
        else:
            ax.add_patch(Rectangle((a[i], a[j]), b[i] - a[i], b[j] - a[j], fc=fc, ec="k",
                                   lw=0.9 if hollow else 0.6, alpha=0.35 if "belt" in mat else 0.9))
        for c, ca, cb in _clipped_cuts(p):
            hfc = "none" if hollow else "white"
            if c[0] == "cylx" and view == "end":
                ax.add_patch(Circle((c[1][1], c[1][2]), c[2][1] / 2, fc=hfc, ec="k", lw=0.6, ls="--"))
            else:
                ax.add_patch(Rectangle((ca[i], ca[j]), cb[i] - ca[i], cb[j] - ca[j], fc=hfc,
                                       ec="k", lw=0.6, ls="--"))
    ax.set_title(title, fontsize=10, fontweight="bold", loc="left")
    ax.set_aspect("equal")
    ax.axis("off")


def dim(ax, p1, p2, off, text=None, fs=7):
    """Linear dimension between p1 and p2 (horizontal if same y, else vertical),
    offset by `off` mm perpendicular to the measured direction."""
    (x1, y1), (x2, y2) = p1, p2
    horiz = abs(y1 - y2) < abs(x1 - x2)
    if horiz:
        y = (y1 if off < 0 else max(y1, y2)) + off
        for x, yy in ((x1, y1), (x2, y2)):
            ax.plot([x, x], [yy, y], "k-", lw=0.35)
        ax.annotate("", (x1, y), (x2, y), arrowprops=dict(arrowstyle="<->", lw=0.6, shrinkA=0, shrinkB=0))
        ax.text((x1 + x2) / 2, y, text or f"{abs(x2 - x1):g}", ha="center", va="bottom", fontsize=fs,
                bbox=dict(fc="white", ec="none", pad=0.5))
    else:
        x = (x1 if off < 0 else max(x1, x2)) + off
        for xx, y in ((x1, y1), (x2, y2)):
            ax.plot([xx, x], [y, y], "k-", lw=0.35)
        ax.annotate("", (x, y1), (x, y2), arrowprops=dict(arrowstyle="<->", lw=0.6, shrinkA=0, shrinkB=0))
        ax.text(x, (y1 + y2) / 2, text or f"{abs(y2 - y1):g}", ha="center", va="center", fontsize=fs,
                rotation=90, bbox=dict(fc="white", ec="none", pad=0.5))


def note(ax, xy, text, xytext):
    ax.annotate(text, xy, xytext, fontsize=6.5, arrowprops=dict(arrowstyle="-", lw=0.4),
                ha="left", va="center")


def _prism(part):
    name, kind, lo, hi, mat, cuts = part
    if kind == "box":
        (x0, y0, z0), (x1, y1, z1) = lo, hi
        v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
             (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        f = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (1, 2, 6, 5), (0, 3, 7, 4)]
        return [[v[k] for k in face] for face in f]
    r, n = hi[0] / 2, 16
    ring = [(lo[0] + r * math.cos(2 * math.pi * k / n), lo[1] + r * math.sin(2 * math.pi * k / n)) for k in range(n)]
    faces = [[(x, y, lo[2]) for x, y in ring], [(x, y, hi[2]) for x, y in ring]]
    for k in range(n):
        (xa, ya), (xb, yb) = ring[k], ring[(k + 1) % n]
        faces.append([(xa, ya, lo[2]), (xb, yb, lo[2]), (xb, yb, hi[2]), (xa, ya, hi[2])])
    return faces


def iso(ax, parts, title, hide=()):
    for p in parts:
        if p[0] in hide:
            continue
        see_through = any(k in p[4] for k in ("belt", "coroplast", "PP 3", "aluminium", "PVC", "cloth"))
        ax.add_collection3d(Poly3DCollection(_prism(p), fc=_color(p[4]), ec="k", lw=0.2,
                                             alpha=0.3 if see_through else 0.9))
    pts = [c for p in parts for c in _extent(p)]
    lo = [min(c[k] for c in pts) for k in range(3)]
    hi = [max(c[k] for c in pts) for k in range(3)]
    ax.set_xlim(lo[0], hi[0]); ax.set_ylim(lo[1], hi[1]); ax.set_zlim(lo[2], hi[2])
    ax.set_box_aspect([hi[k] - lo[k] for k in range(3)])
    ax.view_init(elev=25, azim=-55)
    ax.set_axis_off()
    ax.set_title(title, fontsize=10, fontweight="bold", loc="left")


def cut_list(ax, parts, title):
    rows = []
    for name, kind, lo, hi, mat, cuts in parts:
        if "reference" in mat or kind != "box":
            continue
        d = sorted(round(hi[k] - lo[k], 1) for k in range(3))
        holes = "; ".join(
            ("{:g}x{:g}".format(*sorted((round(b[k] - a[k]) for k in range(3)), reverse=True)[:2])
             if c[0] == "box" else f"Ø{c[2][1]:g}")
            for c, a, b in _clipped_cuts((name, kind, lo, hi, mat, cuts))) or "-"
        rows.append([name, f"{d[2]:g} x {d[1]:g} x {d[0]:g}", mat, holes])
    ax.axis("off")
    ax.set_title(title, fontsize=10, fontweight="bold", loc="left")
    t = ax.table(cellText=rows, colLabels=["Part", "Size L x W x T (mm)", "Material", "Holes / cut-outs (mm)"],
                 loc="upper left", cellLoc="left", colWidths=[0.24, 0.2, 0.36, 0.2])
    t.auto_set_font_size(False)
    t.set_fontsize(6.5)
    t.scale(1, 1.25)


def sheet(title, fname, parts, dims, notes, hide_iso=(), ghost=None):
    fig = plt.figure(figsize=(16.54, 11.69))          # A3 landscape
    gs = fig.add_gridspec(2, 3, left=0.03, right=0.98, top=0.9, bottom=0.12, wspace=0.12, hspace=0.18)
    axes = {"front": fig.add_subplot(gs[0, 0]), "end": fig.add_subplot(gs[0, 1]),
            "top": fig.add_subplot(gs[1, 0])}
    titles = {"front": "FRONT VIEW (operator side, belt flows left → right)",
              "end": "END VIEW (looking along the belt)", "top": "TOP VIEW"}
    for v, ax in axes.items():
        draw_view(ax, parts, v, titles[v], (ghost or {}).get(v, ()))
        for d in dims.get(v, []):
            dim(ax, *d)
        for n in notes.get(v, []):
            note(ax, *n)
        ax.autoscale_view()
        x0, x1 = ax.get_xlim(); y0, y1 = ax.get_ylim()
        px, py = 0.12 * (x1 - x0), 0.12 * (y1 - y0)
        ax.set_xlim(x0 - px, x1 + px); ax.set_ylim(y0 - py, y1 + py)
    iso(fig.add_subplot(gs[0, 2], projection="3d"), [p for p in parts if p[0] not in hide_iso],
        "ISOMETRIC" + (" (front wall hidden)" if hide_iso else ""))
    cut_list(fig.add_subplot(gs[1, 1:]), parts, "PARTS / CUT LIST (from the CAD model)")
    fig.suptitle(title, fontsize=15, fontweight="bold", x=0.03, ha="left")
    fig.text(0.03, 0.925, "Fish Fillet Freshness Inspection & Sorting System  ·  all dimensions in mm  ·  "
             "do not scale the drawing", fontsize=9)
    fig.text(0.03, 0.03, "PROVISIONAL — belt width 200 mm assumed (measurement M-14 pending). Re-check every "
             "width against the measured belt and frame before cutting. Source: cad/station_geometry.py; "
             "model: cad/parts/*.FCStd", fontsize=8.5, color="#b71c1c")
    for ext in ("pdf", "png"):
        fig.savefig(os.path.join(HERE, f"{fname}.{ext}"), dpi=150)
    plt.close(fig)
    print("wrote", fname)


# ---------------- Sheet 1: camera hood ----------------
L, W, H, t = g.HOOD_L, g.HOOD_W, g.HOOD_H, g.HOOD_T
sheet("SHEET 1 — CAMERA HOOD (Station 1)", "sheet1_camera_hood", g.HOOD,
      dims={
          "front": [((-L / 2, 0), (L / 2, 0), -40),
                    ((-L / 2, 0), (-L / 2, H), -40),
                    ((L / 2, 0), (L / 2, g.LENS_Z), 30, f"lens {g.LENS_Z}"),
                    ((L / 2 + 0.1, 0), (L / 2 + 0.1, g.DIFFUSER_Z), 75, f"diffuser {g.DIFFUSER_Z}"),
                    ((-55, H), (-55, H + 40), -185, "Pi box 40")],
          "end": [((-W / 2, 0), (W / 2, 0), -40),
                  ((-g.HOOD_OPEN_W / 2, g.HOOD_OPEN_H), (g.HOOD_OPEN_W / 2, g.HOOD_OPEN_H), 25,
                   f"opening {g.HOOD_OPEN_W}"),
                  ((W / 2, 0), (W / 2, g.HOOD_OPEN_H), 25, f"{g.HOOD_OPEN_H}"),
                  ((-g.BELT_W / 2, -5), (g.BELT_W / 2, -5), -70, f"belt {g.BELT_W} (assumed)"),
                  ((-W / 2, 0), (-W / 2, H), -35)],
          "top": [((-L / 2, -W / 2), (L / 2, -W / 2), -40),
                  ((L / 2, -W / 2), (L / 2, W / 2), 40),
                  ((-55, 130), (55, 130), 30, "Pi box 110"),
                  ((-L / 2, 50), (-L / 2, 130), -30, "80")],
      },
      notes={"front": [((150, g.LED_Z + 1), "LED strip faces UP at diffuser", (240, 450)),
                       ((25, 291), "acrylic window", (240, 250)),
                       ((-225, 30), "curtain over opening", (-330, 120))],
             "end": [((0, 306), "Camera Module 3 NoIR", (60, 270))],
             "top": []},
      hide_iso=("side_wall_front", "curtain_inlet"),
      ghost={"front": ("side_wall_front", "curtain_inlet", "curtain_outlet"), "end": ("curtain_inlet",),
             "top": ("roof", "pi_box", "diffuser")})

# ---------------- Sheet 2: VOC tunnel ----------------
TL, IW, IH, TT = g.TUN_L, g.TUN_IW, g.TUN_IH, g.TUN_T
sheet("SHEET 2 — VOC TUNNEL (Station 2)", "sheet2_voc_tunnel", g.VOC,
      dims={
          "front": [((-TL / 2, 0), (TL / 2, 0), -30),
                    ((-TL / 2, 0), (-TL / 2, IH), -25, f"inside {IH}"),
                    ((TL / 2, 0), (TL / 2, IH + TT), 20, f"{IH + TT}"),
                    ((TL / 2, 0), (TL / 2, 144), 55, "144 to lid top")],
          "end": [((-IW / 2, 0), (IW / 2, 0), 30, f"inside {IW}"),
                  ((-IW / 2 - TT, 0), (IW / 2 + TT, 0), -30, f"outside {IW + 2 * TT}"),
                  ((-g.BELT_W / 2, -5), (g.BELT_W / 2, -5), -65, f"belt {g.BELT_W} (assumed)")],
          "top": [((-TL / 2, -IW / 2 - TT), (TL / 2, -IW / 2 - TT), -30),
                  ((TL / 2, -IW / 2 - TT), (TL / 2, IW / 2 + TT), 30)],
      },
      notes={"front": [((-140, 40), "PVC strip curtain (both ends)", (-260, 130)),
                       ((0, 120), "sensor cell (Sheet 3)", (100, 170))],
             "end": [], "top": [((0, 0), "roof hole 60 x 40 under cell", (90, 160))]},
      hide_iso=("side_wall_front", "curtain_inlet"),
      ghost={"front": ("side_wall_front", "cell_body"), "end": ("curtain_inlet", "cell_body"),
             "top": ("cell_lid", "sensor_board")})

# ---------------- Sheet 3: VOC sensor cell ----------------
z0 = g.TUN_IH + g.TUN_T
zi, zt = z0 + g.CELL_T, z0 + g.CELL_T + g.CELL_IH
ox, oy = g.CELL_IL / 2 + g.CELL_T, g.CELL_IW / 2 + g.CELL_T
cell_view = [p for p in g.CELL]
sheet("SHEET 3 — VOC SENSOR CELL (on the tunnel roof)", "sheet3_voc_sensor_cell", cell_view,
      dims={
          "front": [((-ox, z0), (ox, z0), -12, f"outside {2 * ox:g}"),
                    ((-g.CELL_IL / 2, zt), (g.CELL_IL / 2, zt), 14, f"inside {g.CELL_IL}"),
                    ((-ox, zi), (-ox, zt), -10, f"inside {g.CELL_IH}"),
                    ((ox + 10, zi + g.CELL_IH / 2 - 20), (ox + 10, zi + g.CELL_IH / 2 + 20), 6, "fan 40")],
          "end": [((-oy, z0), (oy, z0), -12, f"outside {2 * oy:g}"),
                  ((-g.CELL_IW / 2, zt), (g.CELL_IW / 2, zt), 14, f"inside {g.CELL_IW}"),
                  ((oy, z0), (oy, zt + g.CELL_T), 10, f"{zt + g.CELL_T - z0:g}")],
          "top": [((-35, -25), (35, -25), -22, "mesh 70"),
                  ((-35, -25), (-35, 25), -18, "mesh 50"),
                  ((-ox, oy), (ox, oy), 10, f"{2 * ox:g}")],
      },
      notes={"front": [((-15, zt - 20), "MQ-137", (-90, zt + 25)),
                       ((20, zt - 20), "TGS2603", (30, zt + 25)),
                       ((-59, zi + 17), "AHT20", (-100, zi - 15)),
                       ((0, zi + 0.5), "mesh over 60x40 floor hole", (10, z0 - 15))],
             "end": [((0, zi + g.CELL_IH / 2), "Ø38 fan hole (dashed)", (25, zt + 20))],
             "top": []},
      hide_iso=("cell_lid",),
      ghost={"front": ("cell_body",), "end": ("cell_body",), "top": ("cell_lid", "sensor_board", "cell_body")})
