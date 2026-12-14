"""Fish fillet inspection & sorting machine - deterministic kinematic animation.

Run headless (Blender 5.2):
  blender -b --factory-startup --python make_animation.py            # build + save .blend
  blender -b fish_sorter_cycle.blend -a                              # render the MP4

All geometry is PROVISIONAL (docs/MECHANICAL_DESIGN.md rev 2, A-20): the owned
conveyor has not been measured yet (M-14). Units: metres. Axes: x along the
belt from the tail pulley centre (product flows +x), y = rear (+) / front (-),
z = up. Assumptions are listed in ANIMATION_NOTES.md.
"""
import math
import os

import bmesh
import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
FPS = 30
V_BELT = 0.15  # m/s, STATE_MACHINE / MECHANICAL_DESIGN s4
SPD = 1.0      # display speed-up of belt motion for the current cycle (stated in captions)

# ---------------------------------------------------------------- dimensions (PROVISIONAL)
Z_BELT = 0.850            # belt top
R_PUL = 0.025             # pulley radius (D 50)
Z_PUL = Z_BELT - 0.003 - R_PUL
X_HEAD = 1.500
X_S1, X_CAM, X_VOC, X_S3 = 0.400, 0.700, 1.150, 1.430
X_LOAD = 0.175
RAIL_Y = 0.135            # rail centre (40x40 section), rail spans 0.115..0.155
FIL_L, FIL_W, FIL_T = 0.200, 0.090, 0.022   # fillet envelope (A-02 range)
Z_FIL = Z_BELT + FIL_T / 2
AX = 1.680                # swivel chute vertical axis x (inlet under funnel)
ZP = 0.700                # chute floor top surface at the axis
CHUTE_INC = math.radians(35)
ANG = {"FRESH": -40.0, "REJECT": 0.0, "SPOILED": 40.0}   # degrees, REJECT = home
BIN_R = 0.38              # bin centre radius from chute axis



def fr(t):
    return 1 + int(round(t * FPS))


# ---------------------------------------------------------------- scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scn = bpy.context.scene
scn.render.engine = 'BLENDER_EEVEE'
scn.render.resolution_x, scn.render.resolution_y = 1280, 720
scn.render.resolution_percentage = 100
scn.render.fps = FPS
scn.eevee.taa_render_samples = 16
scn.view_settings.view_transform = 'Standard'

world = bpy.data.worlds.new("World")
scn.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.78, 0.80, 0.83, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 0.45


def font(bold=False):
    p = r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf"
    return bpy.data.fonts.load(p, check_existing=True) if os.path.exists(p) else None


F_REG, F_BOLD = font(False), font(True)


# ---------------------------------------------------------------- materials
def mat(name, rgb, alpha=1.0, emit=0.0, rough=0.5, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if alpha < 1.0:
        b.inputs["Alpha"].default_value = alpha
        m.surface_render_method = 'BLENDED'
    if emit:
        b.inputs["Emission Color"].default_value = (*rgb, 1)
        b.inputs["Emission Strength"].default_value = emit
    m.diffuse_color = (*rgb, alpha)
    return m


def flat(name, rgb, alpha=1.0, strength=1.0):
    """Unlit (emission) material for HUD text, beams, lamps."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs[0].default_value = (*rgb, 1)
    em.inputs[1].default_value = strength
    if alpha < 1.0:
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs[0].default_value = alpha
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs[0])
        m.surface_render_method = 'BLENDED'
    else:
        nt.links.new(em.outputs[0], out.inputs[0])
    return m


M_FRAME = mat("frame_alu", (0.55, 0.57, 0.60), rough=0.35, metal=0.6)
M_STEEL = mat("steel", (0.70, 0.71, 0.72), rough=0.3, metal=0.8)
M_DARK = mat("dark", (0.08, 0.08, 0.09), rough=0.5)
M_HDPE = mat("hdpe_white", (0.92, 0.92, 0.90), rough=0.6)
M_BED = mat("slider_bed", (0.35, 0.36, 0.38), rough=0.6)
M_ST1 = mat("station1_yellow", (0.95, 0.75, 0.10), rough=0.6)
M_ST1_GLASS = mat("station1_front_see_through", (0.95, 0.80, 0.20), alpha=0.18, rough=0.2)
M_ST2 = mat("station2_green_PP", (0.25, 0.70, 0.35), alpha=0.35, rough=0.3)
M_ST2_SOLID = mat("station2_green", (0.20, 0.60, 0.30), rough=0.5)
M_CURTAIN = mat("blackout_curtain", (0.05, 0.05, 0.05), rough=0.9)
M_STRIP = mat("pvc_strip", (0.75, 0.85, 0.85), alpha=0.45, rough=0.2)
M_ALU = mat("cell_alu", (0.80, 0.81, 0.83), rough=0.25, metal=0.9)
M_ENCL = mat("enclosure_orange", (0.95, 0.42, 0.05), rough=0.5)
M_MOTOR = mat("nema23", (0.12, 0.12, 0.13), rough=0.4, metal=0.5)
M_SERVO = mat("servo", (0.05, 0.10, 0.30), rough=0.4)
M_SENSOR = mat("m18_sensor", (0.75, 0.65, 0.15), rough=0.3, metal=0.7)
M_PI = mat("pi_case", (0.75, 0.10, 0.20), rough=0.5)
M_PCB = mat("pcb", (0.05, 0.35, 0.12), rough=0.5)
M_LED = flat("led_strip", (1.0, 0.97, 0.88), strength=4.0)
M_FLOOR = mat("floor", (0.62, 0.63, 0.65), rough=0.8)
M_BIN = {"FRESH": mat("bin_fresh", (0.10, 0.65, 0.20)),
         "REJECT": mat("bin_reject", (0.95, 0.65, 0.05)),
         "SPOILED": mat("bin_spoiled", (0.80, 0.12, 0.10))}


def belt_mat(name):
    """Blue belt with a light cross line every 100 mm; Mapping x keyed to belt travel."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value = 0.55
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mul = nt.nodes.new("ShaderNodeMath"); mul.operation = 'MULTIPLY'; mul.inputs[1].default_value = 10.0
    frc = nt.nodes.new("ShaderNodeMath"); frc.operation = 'FRACT'
    lt = nt.nodes.new("ShaderNodeMath"); lt.operation = 'LESS_THAN'; lt.inputs[1].default_value = 0.06
    mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = 'RGBA'
    mix.inputs[6].default_value = (0.05, 0.22, 0.55, 1)
    mix.inputs[7].default_value = (0.55, 0.70, 0.90, 1)
    nt.links.new(tc.outputs["Object"], mp.inputs[0])
    nt.links.new(mp.outputs[0], sep.inputs[0])
    nt.links.new(sep.outputs[0], mul.inputs[0])
    nt.links.new(mul.outputs[0], frc.inputs[0])
    nt.links.new(frc.outputs[0], lt.inputs[0])
    nt.links.new(lt.outputs[0], mix.inputs[0])
    nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    m.diffuse_color = (0.05, 0.22, 0.55, 1)
    return m, mp.inputs["Location"]


M_BELT_TOP, MAP_TOP = belt_mat("belt_top")
M_BELT_BOT, MAP_BOT = belt_mat("belt_return")
M_BELT_WRAP = mat("belt_wrap", (0.05, 0.22, 0.55), rough=0.55)


# ---------------------------------------------------------------- geometry helpers
def link(ob, m=None, parent=None):
    if m:
        ob.data.materials.append(m)
    if parent:
        ob.parent = parent
    return ob


def box(name, x0, x1, y0, y1, z0, z1, m, parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))
    ob = bpy.context.object
    ob.name = name
    ob.scale = (x1 - x0, y1 - y0, z1 - z0)
    return link(ob, m, parent)


def cbox(name, c, s, m, parent=None, rot=(0, 0, 0)):
    """Box by centre and size, optional rotation."""
    bpy.ops.mesh.primitive_cube_add(size=1, location=c, rotation=rot)
    ob = bpy.context.object
    ob.name = name
    ob.scale = s
    return link(ob, m, parent)


def cyl(name, c, r, depth, axis, m, parent=None, verts=32):
    rot = {"x": (0, math.pi / 2, 0), "y": (math.pi / 2, 0, 0), "z": (0, 0, 0)}[axis]
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=depth, location=c, rotation=rot, vertices=verts)
    ob = bpy.context.object
    ob.name = name
    return link(ob, m, parent)


def mesh_obj(name, verts, faces, m):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    ob = bpy.data.objects.new(name, me)
    scn.collection.objects.link(ob)
    return link(ob, m)


def open_box(name, cx, cy, sx, sy, h, rotz, m, wall=0.006):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(cx, cy, h / 2), rotation=(0, 0, rotz))
    ob = bpy.context.object
    ob.name = name
    ob.scale = (sx, sy, h)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bm = bmesh.new(); bm.from_mesh(ob.data)
    top = [f for f in bm.faces if f.normal.z > 0.9]
    bmesh.ops.delete(bm, geom=top, context='FACES')
    bm.to_mesh(ob.data); bm.free()
    sol = ob.modifiers.new("wall", 'SOLIDIFY'); sol.thickness = wall; sol.offset = -1
    return link(ob, m)


# ---------------------------------------------------------------- floor, frame, belt
box("floor", -0.8, 2.8, -1.2, 1.2, -0.01, 0.0, M_FLOOR)
for side in (-1, 1):
    y0, y1 = sorted((side * 0.115, side * 0.155))
    box(f"rail_{side}", -0.06, 1.56, y0, y1, 0.805, 0.845, M_FRAME)
    for x in (0.05, 1.45):
        box(f"leg_{side}_{x}", x - 0.02, x + 0.02, y0, y1, 0.0, 0.805, M_FRAME)
    box(f"brace_low_{side}", 0.07, 1.43, y0, y1, 0.10, 0.14, M_FRAME)
    # funnel support arms (head end)
    box(f"funnel_arm_{side}", 1.56, 1.70, y0, y1, 0.815, 0.835, M_FRAME)
    box(f"funnel_arm_drop_{side}", 1.56, 1.58, y0, y1, 0.805, 0.815, M_FRAME)
for x in (0.05, 1.45):
    box(f"crossbar_{x}", x - 0.02, x + 0.02, -0.115, 0.115, 0.10, 0.14, M_FRAME)
    box(f"crossbar_hi_{x}", x - 0.02, x + 0.02, -0.115, 0.115, 0.74, 0.78, M_FRAME)
box("slider_bed", 0.03, 1.47, -0.115, 0.115, 0.835, 0.847, M_BED)
belt_top = box("belt_top_run", 0.0, X_HEAD, -0.100, 0.100, 0.847, Z_BELT, M_BELT_TOP)
belt_bot = box("belt_return_run", 0.0, X_HEAD, -0.100, 0.100, Z_PUL - R_PUL - 0.003, Z_PUL - R_PUL, M_BELT_BOT)
pulleys = []
for nm, x in (("tail", 0.0), ("head", X_HEAD)):
    cyl(f"belt_wrap_{nm}", (x, 0, Z_PUL), R_PUL + 0.003, 0.200, "y", M_BELT_WRAP)
    p = cyl(f"pulley_{nm}", (x, 0, Z_PUL), R_PUL, 0.210, "y", M_STEEL, verts=12)
    pulleys.append(p)
cyl("shaft_tail", (0.0, -0.0085, Z_PUL), 0.0075, 0.327, "y", M_STEEL)       # y -0.172..0.155
cyl("shaft_head", (X_HEAD, 0.0125, Z_PUL), 0.0075, 0.335, "y", M_STEEL)     # y -0.155..0.180
# slotted disc + slot sensor on idler shaft (front side)
disc = cyl("slotted_disc_20slot", (0.0, -0.165, Z_PUL), 0.030, 0.002, "y", M_DARK, verts=20)
pulleys.append(disc)
box("slot_sensor_bracket", 0.020, 0.050, -0.160, -0.155, 0.805, 0.845, M_FRAME)
box("slot_sensor", 0.022, 0.045, -0.172, -0.160, 0.835, 0.858, M_DARK)
# NEMA 23 direct drive at head pulley (rear)
cyl("jaw_coupling", (X_HEAD, 0.175, Z_PUL), 0.0125, 0.020, "y", M_STEEL)
box("motor_plate", X_HEAD - 0.045, X_HEAD + 0.045, 0.190, 0.195, Z_PUL - 0.045, Z_PUL + 0.045, M_FRAME)
for dx in (-0.032, 0.032):
    for z in (0.811, 0.838):
        cyl(f"motor_standoff_{dx}_{z}", (X_HEAD + dx, 0.1725, z), 0.004, 0.035, "y", M_STEEL)
box("NEMA23_motor", X_HEAD - 0.0282, X_HEAD + 0.0282, 0.195, 0.251, Z_PUL - 0.0282, Z_PUL + 0.0282, M_MOTOR)

# side guides with brackets (gaps at S1 / S3 beams, hood and tunnel have their own walls)
for x0, x1 in ((0.05, 0.385), (0.415, 0.47), (0.93, 0.99), (1.31, 1.415)):
    for side in (-1, 1):
        y0, y1 = sorted((side * 0.080, side * 0.084))
        box(f"guide_{x0}_{side}", x0, x1, y0, y1, 0.852, 0.885, M_HDPE)
        for xb in (x0 + 0.005, x1 - 0.015):
            ya, yb = sorted((side * 0.084, side * 0.125))
            box(f"guide_brk_{xb}_{side}", xb, xb + 0.010, ya, yb, 0.880, 0.885, M_FRAME)
            ya, yb = sorted((side * 0.120, side * 0.125))
            box(f"guide_post_{xb}_{side}", xb, xb + 0.010, ya, yb, 0.845, 0.880, M_FRAME)


# ---------------------------------------------------------------- through-beam sensors S1, S3
def through_beam(tag, x):
    z = Z_BELT + 0.004   # beam <= 4 mm above belt (MECHANICAL_DESIGN s2)
    for side in (-1, 1):
        y0, y1 = sorted((side * 0.155, side * 0.160))
        box(f"{tag}_bracket_{side}", x - 0.015, x + 0.015, y0, y1, 0.805, 0.875, M_FRAME)
        cyl(f"{tag}_M18_{'rx' if side > 0 else 'tx'}", (x, side * 0.185, z), 0.009, 0.050, "y", M_SENSOR)
    bm = flat(f"{tag}_beam_mat", (0.1, 0.9, 0.3), strength=3.0)
    cyl(f"{tag}_beam", (x, 0, z), 0.0018, 0.320, "y", bm, verts=8)
    return bm


BEAM = {"S1": (X_S1, through_beam("S1", X_S1)), "S3": (X_S3, through_beam("S3", X_S3))}

# ---------------------------------------------------------------- Station 1: camera hood
HX0, HX1, HTOP = 0.48, 0.92, Z_BELT + 0.380
box("hood_wall_rear", HX0, HX1, 0.148, 0.152, 0.845, HTOP, M_ST1)
box("hood_wall_front_(see-through)", HX0, HX1, -0.152, -0.148, 0.845, HTOP, M_ST1_GLASS)
box("hood_roof", HX0, HX1, -0.152, 0.152, HTOP - 0.004, HTOP, M_ST1)
for x in (HX0, HX1 - 0.004):
    box(f"hood_end_header_{x}", x, x + 0.004, -0.148, 0.148, 0.92, HTOP - 0.004, M_ST1)
    for i in range(8):
        y0 = -0.148 + i * 0.037
        box(f"hood_curtain_{x}_{i}", x, x + 0.003, y0 + 0.001, y0 + 0.036, 0.885, 0.92, M_CURTAIN)
box("hood_diffuser", HX0 + 0.004, HX1 - 0.004, -0.148, 0.148, 1.185, 1.189, M_HDPE)
for side in (-1, 1):
    y0, y1 = sorted((side * 0.140, side * 0.148))
    box(f"hood_LED_strip_{side}", HX0 + 0.02, HX1 - 0.02, y0, y1, 1.170, 1.176, M_LED)
cyl("camera_standoff", (X_CAM, 0, (1.162 + HTOP - 0.004) / 2), 0.004, HTOP - 0.004 - 1.162, "z", M_STEEL)
box("PiCam3_NoIR_board", X_CAM - 0.0125, X_CAM + 0.0125, -0.012, 0.012, 1.156, 1.162, M_PCB)
cyl("PiCam3_lens", (X_CAM, 0, 1.153), 0.005, 0.006, "z", M_DARK)
box("Pi4B_box", 0.79, 0.89, 0.02, 0.095, HTOP, HTOP + 0.032, M_PI)
# camera field of view (390 x 224 mm at the belt), shown only at capture
fov_z = Z_BELT + 0.001
fov = mesh_obj("camera_FOV", [(X_CAM, 0, 1.150), (X_CAM - 0.195, -0.112, fov_z), (X_CAM + 0.195, -0.112, fov_z),
                              (X_CAM + 0.195, 0.112, fov_z), (X_CAM - 0.195, 0.112, fov_z)],
               [(0, 1, 2), (0, 2, 3), (0, 3, 4), (0, 4, 1), (1, 2, 3, 4)],
               flat("fov_flash", (1.0, 1.0, 0.6), alpha=0.22, strength=1.0))

# ---------------------------------------------------------------- Station 2: VOC tunnel + sensor cell
TX0, TX1, TROOF = 1.00, 1.30, Z_BELT + 0.080
for side in (-1, 1):
    y0, y1 = sorted((side * 0.110, side * 0.114))
    box(f"tunnel_wall_{side}", TX0, TX1, y0, y1, 0.849, TROOF + 0.004, M_ST2)
    y0, y1 = sorted((side * 0.110, side * 0.150))
    box(f"tunnel_flange_{side}", TX0, TX1, y0, y1, 0.845, 0.849, M_ST2_SOLID)
box("tunnel_roof", TX0, TX1, -0.114, 0.114, TROOF, TROOF + 0.004, M_ST2)
for x in (TX0, TX1 - 0.002):
    for i in range(6):
        y0 = -0.110 + i * 0.0367
        box(f"tunnel_strip_{x}_{i}", x, x + 0.002, y0 + 0.001, y0 + 0.0357, 0.885, TROOF, M_STRIP)
box("ss_mesh_barrier", X_VOC - 0.04, X_VOC + 0.04, -0.03, 0.03, TROOF - 0.002, TROOF, M_STEEL)
CZ0, CZ1 = TROOF + 0.004, TROOF + 0.064
box("cell_rear", X_VOC - 0.05, X_VOC + 0.05, 0.046, 0.050, CZ0, CZ1, M_ALU)
box("cell_left", X_VOC - 0.05, X_VOC - 0.046, -0.050, 0.046, CZ0, CZ1, M_ALU)
box("cell_right", X_VOC + 0.046, X_VOC + 0.05, -0.050, 0.046, CZ0, CZ1, M_ALU)
box("cell_front_(see-through)", X_VOC - 0.046, X_VOC + 0.046, -0.050, -0.046, CZ0, CZ1,
    mat("cell_window", (0.8, 0.9, 0.95), alpha=0.15))
box("cell_lid_pcb", X_VOC - 0.05, X_VOC + 0.05, -0.05, 0.05, CZ1, CZ1 + 0.003, M_PCB)
box("cell_drip_roof", X_VOC - 0.065, X_VOC + 0.065, -0.065, 0.065, CZ1 + 0.003, CZ1 + 0.006, M_ALU)
M_SENS_GLOW = flat("voc_sensor_glow", (0.95, 0.55, 0.15), strength=0.3)
cyl("TGS2603", (X_VOC - 0.025, -0.01, CZ1 - 0.008), 0.0047, 0.016, "z", M_STEEL)
cyl("MQ-137", (X_VOC + 0.015, -0.01, CZ1 - 0.012), 0.0105, 0.024, "z", M_STEEL)
cyl("MQ-137_mesh_cap", (X_VOC + 0.015, -0.01, CZ1 - 0.025), 0.0095, 0.002, "z", M_SENS_GLOW)
cyl("TGS2603_cap", (X_VOC - 0.025, -0.01, CZ1 - 0.017), 0.0042, 0.002, "z", M_SENS_GLOW)
box("AHT20_board", X_VOC - 0.044, X_VOC - 0.034, 0.025, 0.035, CZ0 + 0.020, CZ0 + 0.030, M_PCB)
box("purge_fan_frame", X_VOC - 0.02, X_VOC + 0.02, 0.050, 0.060, CZ0 + 0.010, CZ0 + 0.050, M_DARK)
fan = cbox("purge_fan_blades", (X_VOC, 0.062, CZ0 + 0.030), (0.034, 0.004, 0.006), M_HDPE)
vapour = cyl("headspace_vapour", (X_VOC, 0, (Z_BELT + 0.025 + TROOF) / 2), 0.07, TROOF - Z_BELT - 0.03, "z",
             flat("vapour", (0.6, 0.9, 0.4), alpha=0.18, strength=1.0))

# ---------------------------------------------------------------- swivel chute, servo, switches, bins
bpy.ops.mesh.primitive_cone_add(radius1=0.10, radius2=0.14, depth=0.045, location=(AX, 0, 0.8125),
                                vertices=40, end_fill_type='NOTHING')
funnel = bpy.context.object; funnel.name = "inlet_funnel_(fixed)"
funnel.modifiers.new("wall", 'SOLIDIFY').thickness = 0.004
link(funnel, M_HDPE)

pivot = bpy.data.objects.new("chute_pivot", None)
scn.collection.objects.link(pivot)
pivot.location = (AX, 0, ZP)
ci, si = math.cos(CHUTE_INC), math.sin(CHUTE_INC)
U0, U1 = -0.01, 0.30           # 300 mm chute from the axis -> outlet radius 300 cos35 = 246 mm (MECH s8)


def on_incline(u, h=0.0):
    """Local point on chute floor top at incline distance u, height h along floor normal."""
    return (u * ci + h * si, 0.0, -u * si + h * ci)


um = (U0 + U1) / 2
cbox("chute_floor", on_incline(um, -0.002), (U1 - U0, 0.158, 0.004), M_HDPE, pivot, (0, CHUTE_INC, 0))
for side in (-1, 1):
    c = list(on_incline(um, 0.025)); c[1] = side * 0.077
    cbox(f"chute_side_{side}", c, (U1 - U0, 0.004, 0.054), M_HDPE, pivot, (0, CHUTE_INC, 0))
cbox("chute_back_wall", on_incline(U0 - 0.002, 0.025), (0.004, 0.158, 0.054), M_HDPE, pivot, (0, CHUTE_INC, 0))
cyl("chute_hub", (0, 0, -0.030), 0.025, 0.050, "z", M_STEEL, pivot)            # z 0.645..0.695
cbox("chute_cam", (-0.035, 0, -0.050), (0.020, 0.008, 0.010), M_STEEL, pivot)  # r 0.025..0.045
box("flanged_bearing", AX - 0.035, AX + 0.035, -0.035, 0.035, 0.630, 0.645, M_STEEL)
box("bearing_plate", AX - 0.10, AX + 0.05, -0.065, 0.065, 0.620, 0.630, M_FRAME)
box("servo_DS3218", AX - 0.02, AX + 0.02, -0.01, 0.01, 0.580, 0.620, M_SERVO)
box("chute_post", AX - 0.10, AX - 0.06, -0.02, 0.02, 0.01, 0.620, M_FRAME)
box("chute_post_foot", AX - 0.18, AX + 0.02, -0.10, 0.10, 0.0, 0.01, M_FRAME)
SW_MAT = {}
for k, a in ANG.items():
    th = math.radians(180 + a)
    sm = mat(f"switch_{k}", (0.15, 0.15, 0.15))
    SW_MAT[k] = sm
    cbox(f"microswitch_{k}", (AX + 0.052 * math.cos(th), 0.052 * math.sin(th), 0.645),
         (0.012, 0.020, 0.030), sm, rot=(0, 0, th))
LABEL_TXT = {"FRESH": "FRESH  (-40\u00b0)", "REJECT": "REJECT / HOLD  (0\u00b0, home)", "SPOILED": "SPOILED  (+40\u00b0)"}
BIN_POS = {}
for k, a in ANG.items():
    th = math.radians(a)
    cx, cy = AX + BIN_R * math.cos(th), BIN_R * math.sin(th)
    BIN_POS[k] = (cx, cy)
    open_box(f"bin_{k}", cx, cy, 0.24, 0.16, 0.42, th, M_BIN[k])

# ---------------------------------------------------------------- electrical enclosure, cable tray, controls
box("enclosure_post_a", 0.13, 0.17, 0.31, 0.35, 0.0, 0.95, M_FRAME)
box("enclosure_post_b", 0.37, 0.41, 0.31, 0.35, 0.0, 0.95, M_FRAME)
box("electrical_enclosure", 0.10, 0.44, 0.20, 0.36, 0.95, 1.25, M_ENCL)
box("enclosure_drip_roof", 0.08, 0.46, 0.18, 0.38, 1.25, 1.26, M_ENCL)
box("enclosure_door", 0.12, 0.42, 0.199, 0.200, 0.97, 1.23, mat("enclosure_door", (0.80, 0.33, 0.03)))
box("cable_tray", 0.18, 1.62, 0.18, 0.24, 0.90, 0.91, M_DARK)
box("cable_tray_lip", 0.18, 1.62, 0.235, 0.24, 0.91, 0.925, M_DARK)
box("tray_to_enclosure_duct", 0.20, 0.26, 0.20, 0.235, 0.91, 0.95, M_DARK)
for x in (0.25, 0.95, 1.33):
    box(f"tray_bracket_v_{x}", x, x + 0.01, 0.155, 0.16, 0.805, 0.90, M_FRAME)
    box(f"tray_bracket_h_{x}", x, x + 0.01, 0.155, 0.24, 0.895, 0.90, M_FRAME)
box("control_box_bracket", 0.11, 0.31, -0.24, -0.155, 0.840, 0.845, M_FRAME)
box("control_box", 0.12, 0.30, -0.235, -0.165, 0.845, 0.900, mat("ctrl_box", (0.25, 0.27, 0.30)))
cyl("estop_base", (0.27, -0.20, 0.905), 0.022, 0.010, "z", mat("estop_yellow", (0.95, 0.85, 0.05)))
cyl("estop_mushroom", (0.27, -0.20, 0.920), 0.018, 0.020, "z", mat("estop_red", (0.85, 0.05, 0.05)))
M_LOAD = flat("load_lamp", (0.1, 1.0, 0.2), strength=0.2)
cyl("LOAD_lamp", (0.15, -0.20, 0.905), 0.008, 0.010, "z", M_LOAD)
cyl("CYCLE_START_btn", (0.19, -0.20, 0.905), 0.010, 0.010, "z", mat("btn_green", (0.1, 0.6, 0.15)))
cyl("RESET_btn", (0.225, -0.20, 0.905), 0.010, 0.010, "z", mat("btn_blue", (0.1, 0.25, 0.8)))

# ---------------------------------------------------------------- lights and camera
bpy.ops.object.light_add(type='SUN', location=(0, 0, 5), rotation=(math.radians(40), math.radians(10), math.radians(-30)))
bpy.context.object.data.energy = 1.6
bpy.context.object.data.angle = math.radians(8)
bpy.ops.object.light_add(type='AREA', location=(0.9, -1.2, 2.6), rotation=(math.radians(35), 0, 0))
bpy.context.object.data.energy = 120
bpy.context.object.data.size = 2.5
bpy.ops.object.light_add(type='POINT', location=(X_CAM, 0, 1.0))   # light inside hood (LED stand-in)
bpy.context.object.data.energy = 1.5
bpy.context.object.data.shadow_soft_size = 0.15

cam_data = bpy.data.cameras.new("Cam")
cam_data.lens = 35
cam_data.sensor_width = 36
cam_data.clip_start = 0.005
cam = bpy.data.objects.new("Cam", cam_data)
scn.collection.objects.link(cam)
scn.camera = cam
cam_tgt = bpy.data.objects.new("CamTarget", None)
scn.collection.objects.link(cam_tgt)
tc = cam.constraints.new('TRACK_TO'); tc.target = cam_tgt
tc.track_axis = 'TRACK_NEGATIVE_Z'; tc.up_axis = 'UP_Y'

SHOTS = {  # (camera location, look-at target)
    "ISO": ((-0.15, -2.10, 1.90), (1.05, 0.05, 0.74)),
    "CAM": ((1.00, -1.00, 1.32), (0.70, 0.0, 0.97)),
    "VOC": ((1.40, -0.78, 1.10), (1.15, 0.0, 0.955)),
    "CHUTE": ((2.25, -1.25, 1.80), (1.82, 0.0, 0.50)),
}
cam.location, cam_tgt.location = SHOTS["ISO"]


# ---------------------------------------------------------------- text helpers
def text_obj(name, body, size, m, bold=False, align='CENTER', valign='CENTER'):
    cu = bpy.data.curves.new(name, 'FONT')
    cu.body = body
    cu.size = size
    cu.align_x, cu.align_y = align, valign
    f = F_BOLD if bold else F_REG
    if f:
        cu.font = f
    ob = bpy.data.objects.new(name, cu)
    scn.collection.objects.link(ob)
    ob.data.materials.append(m)
    return ob


M_LBL_TXT = flat("label_text", (0.02, 0.03, 0.06))
M_LBL_BG = flat("label_bg", (1.0, 1.0, 1.0), alpha=0.82)


def label(body, loc, size=0.028, bg=None):
    t = text_obj("lbl_" + body.split("\n")[0][:24], body, size, M_LBL_TXT, bold=True)
    t.location = loc
    c = t.constraints.new('TRACK_TO'); c.target = cam; c.track_axis = 'TRACK_Z'; c.up_axis = 'UP_Y'
    bpy.context.view_layer.update()
    w, h = t.dimensions.x + size * 0.8, t.dimensions.y + size * 0.6
    bpy.ops.mesh.primitive_plane_add(size=1)
    p = bpy.context.object; p.name = t.name + "_bg"
    p.scale = (w, h, 1)
    p.parent = t
    p.location = (0, size * 0.1, -0.001)
    p.data.materials.append(bg or M_LBL_BG)
    return t


label("STATION 1 - CAMERA / CNN\nPi Camera Module 3 NoIR, LED hood", (X_CAM, 0, HTOP + 0.11),
      bg=flat("lbl_st1", (1.0, 0.85, 0.35), alpha=0.9))
label("STATION 2 - VOC\nTGS2603 + MQ-137 + AHT20 cell", (X_VOC, 0, CZ1 + 0.10),
      bg=flat("lbl_st2", (0.55, 0.9, 0.6), alpha=0.9))
label("S1 through-beam", (X_S1, -0.26, 0.78), size=0.030)
label("S3 through-beam", (X_S3, -0.26, 0.78), size=0.030)
label("Load zone", (X_LOAD, 0.0, 1.00), size=0.030)
label("E-stop / CYCLE START / LOAD lamp", (0.21, -0.34, 1.0), size=0.026)
label("NEMA 23 drive\n(head pulley)", (X_HEAD, 0.30, 1.00), size=0.030)
label("Electrical enclosure", (0.27, 0.28, 1.36), size=0.030)
label("Swivel chute\nDS3218-class servo + 3 position switches", (AX - 0.05, -0.24, 0.45), size=0.026)
for k, a in ANG.items():
    th = math.radians(a)
    label(LABEL_TXT[k], (AX + 0.58 * math.cos(th), 0.58 * math.sin(th), 0.47), size=0.030,
          bg=flat(f"lbl_bin_{k}", M_BIN[k].diffuse_color[:3], alpha=0.9))

# HUD, parented to the camera at 0.1 m (half-width 0.0514, half-height 0.0289)
HUD_Z = -0.1
M_HUD = flat("hud_text", (1, 1, 1))
M_HUD_BG = flat("hud_bg", (0.0, 0.02, 0.05), alpha=0.72)


def hud_plane(name, x0, x1, y0, y1):
    bpy.ops.mesh.primitive_plane_add(size=1)
    p = bpy.context.object; p.name = name
    p.scale = (x1 - x0, y1 - y0, 1)
    p.parent = cam
    p.location = ((x0 + x1) / 2, (y0 + y1) / 2, HUD_Z - 0.0002)
    p.data.materials.append(M_HUD_BG)
    return p


hud_plane("hud_top_band", -0.0520, 0.0520, 0.0200, 0.0295)
hud_plane("hud_bottom_band", -0.0520, 0.0520, -0.0295, -0.0258)
foot = text_obj("hud_footer",
                "PROVISIONAL geometry (MECHANICAL_DESIGN.md rev 2) - owned conveyor not yet measured (M-14).   "
                "Deterministic kinematic animation; CNN/VOC results are simulated inputs, not test results.",
                0.00135, M_HUD, align='CENTER', valign='CENTER')
foot.parent = cam; foot.location = (0, -0.0277, HUD_Z)


def set_hidden(ob, hidden, f):
    for c in [ob] + list(ob.children):
        c.hide_render = hidden
        c.hide_viewport = hidden
        c.keyframe_insert("hide_render", frame=f)
        c.keyframe_insert("hide_viewport", frame=f)


def show_between(ob, f0, f1):
    if f0 > 1:
        set_hidden(ob, True, 1)
    set_hidden(ob, False, f0)
    set_hidden(ob, True, f1)


CAPTIONS = []   # (t0, t1, title, detail, colour)


def caption(t0, t1, title, detail, colour=(1, 1, 1)):
    CAPTIONS.append((t0, t1, title, detail, colour))


BADGES = []     # (t0, t1, text)

# ---------------------------------------------------------------- timeline
T = 0.0
S = 0.0
belt_keys = [(0.0, 0.0)]
chute_keys = [(0.0, 0.0)]
fan_on_events = [(0.0, True)]     # fan ON during init purge
shots = [(0.0, "ISO")]
flashes, vapours, load_lamp = [], [], []


def wait(dt):
    global T, S
    T += dt


def belt_move(dist, fil=None, x_start=None):
    """Stop-and-go index at 0.15 m/s; fillet (if given) rides on the belt."""
    global T, S
    dur = dist / (V_BELT * SPD)
    belt_keys.append((T, S))
    if fil is not None:
        fil.key(T, (x_start, 0, Z_FIL))
        fil.key(T + dur, (x_start + dist, 0, Z_FIL))
    T += dur
    S += dist
    belt_keys.append((T, S))
    return dur


def chute_move(deg, dur=0.5):
    global T, S
    chute_keys.append((T, chute_keys[-1][1]))
    T += dur
    chute_keys.append((T, deg))


class Fillet:
    def __init__(self, n, rgb):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=1)
        ob = bpy.context.object
        ob.name = f"fillet_{n}"
        ob.scale = (FIL_L / 2, FIL_W / 2, FIL_T / 2)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        for v in ob.data.vertices:      # taper thickness toward the tail, flatter belly
            taper = 0.55 + 0.45 * (1 - (v.co.x / (FIL_L / 2) + 1) / 2) ** 0.5
            v.co.z *= taper
            v.co.y *= 0.85 + 0.15 * taper
        bpy.ops.object.shade_smooth()
        ob.data.materials.append(mat(f"fillet_{n}_flesh", rgb, rough=0.45))
        self.ob = ob
        self.ob.location = (X_LOAD, 0, 1.2)

    def key(self, t, loc, rot=(0, 0, 0)):
        self.ob.location = loc
        self.ob.rotation_euler = rot
        self.ob.keyframe_insert("location", frame=fr(t))
        self.ob.keyframe_insert("rotation_euler", frame=fr(t))


def chute_world(u, deg, h=FIL_T / 2):
    lx, _, lz = on_incline(u, h)
    th = math.radians(deg)
    return (AX + lx * math.cos(th), lx * math.sin(th), ZP + lz)


def drop_path(fil, t_off, deg):
    """Fillet leaves the head pulley at t_off (centre at x = 1.50) -> funnel -> chute -> bin."""
    th = math.radians(deg)
    fil.key(t_off + 0.30, (1.60, 0, 0.80), (0, math.radians(35), 0))
    fil.key(t_off + 0.55, chute_world(0.10, deg), (0, CHUTE_INC, th))
    fil.key(t_off + 1.05, chute_world(0.28, deg), (0, CHUTE_INC, th))
    fil.key(t_off + 1.30, (AX + BIN_R * math.cos(th), BIN_R * math.sin(th), 0.50), (0, math.radians(45), th))
    fil.key(t_off + 1.65, (AX + BIN_R * math.cos(th), BIN_R * math.sin(th), 0.006 + FIL_T / 2), (0, 0.0, th + 0.15))


def cycle(n, fil, outcome, cnn, voc, decision_txt, fast=False):
    global T, S, SPD
    SPD = 2.0 if fast else 1.0
    v = V_BELT * SPD
    badge_t0 = T
    idn = f"20261021T0930{n:02d}-{n:05d}"
    # READY: operator places the fillet, presses CYCLE START
    t0 = T
    load_lamp.append((T, True))
    if n > 1:
        caption(T, T + 1.6, "READY", "Chute home at REJECT (0\u00b0), belt stopped, LOAD lamp on.  VOC purge of the previous "
                "fillet continues in the background (fan ON).\nOperator places ONE fillet in the load zone and presses CYCLE START.")
    else:
        caption(T, T + 1.6, "READY", "Chute home at REJECT (0\u00b0), belt stopped, LOAD lamp on.  Validated species profile assumed "
                "for this demo\n(the machine ships with none: an UNVALIDATED profile always routes to REJECT).  "
                "Operator places ONE fillet, presses CYCLE START.")
    set_hidden(fil.ob, True, 1)
    set_hidden(fil.ob, False, fr(T))
    fil.key(T - 1 / FPS, (X_LOAD, 0, 1.2))
    fil.key(T + 0.1, (X_LOAD, 0, 1.06))
    fil.key(T + 0.8, (X_LOAD, 0, Z_FIL))
    wait(1.6)
    load_lamp.append((T, False))
    # DETECTING_FILLET
    d = (X_S1 - FIL_L / 2) - X_LOAD
    caption(T, T + d / v, "DETECTING_FILLET", f"Belt forward at 0.15 m/s (belt motion shown {SPD:.0f}x real speed).  Waiting for the S1 "
            "through-beam leading edge (700 mm max).")
    belt_move(d, fil, X_LOAD)
    # CAMERA_POSITIONING
    t1 = T
    d = X_CAM - (X_S1 - FIL_L / 2)
    caption(T, T + d / v + 0.5, "CAMERA_POSITIONING",
            f"S1 edge -> inspection ID {idn} created.  Run to the S1 trailing edge, measure length L,\n"
            "then move the remaining 300 - L/2 mm to centre the fillet under the camera (x = 700 mm); settle 0.5 s.")
    belt_move(d, fil, X_S1 - FIL_L / 2)
    wait(0.5)
    # IMAGE_CAPTURE
    if not fast:
        shots.append((T, "CAM"))
    caption(T, T + 1.0, "IMAGE_CAPTURE", "AT_CAMERA(id) -> one locked-exposure frame (NoIR camera, LED-only light, AWB off).\n"
            "Image validated: exactly one fillet, fully in the 390 x 224 mm field of view.")
    flashes.append((T + 0.25, T + 0.55))
    wait(1.0)
    # CNN_INFERENCE (+ wait for VOC purge baseline from the previous fillet)
    extra = 0.0 if n == 1 else 1.0
    caption(T, T + 1.5 + extra, "CNN_INFERENCE",
            f"YOLO-n-cls on the Raspberry Pi 4B (target p95 <= 2 s, 5 s timeout).   CNN -> {cnn}  (simulated input)" +
            ("" if n == 1 else "\nTransfer waits for VOC baseline ready: remaining purge ~44 s shown as 1 s."))
    wait(1.5 + extra)
    # TRANSFER_TO_VOC
    if not fast:
        shots.append((T, "ISO"))
    caption(T, T + (X_VOC - X_CAM) / v, "TRANSFER_TO_VOC", "Move exactly 450 mm (camera -> tunnel centre x = 1150 mm).  Step count is "
            "cross-checked\nagainst idler slotted-disc pulses (slip > 5 % or > 15 mm -> F_SLIP).  Same fillet, same ID.")
    belt_move(X_VOC - X_CAM, fil, X_CAM)
    # VOC_MEASUREMENT
    if not fast:
        shots.append((T, "VOC"))
    dur = 3.0 if fast else 4.0
    caption(T, T + dur, "VOC_MEASUREMENT", f"Purge fan OFF; headspace diffuses through the mesh into the sensor cell.  "
            f"Equilibrate 10 s + sample 30 s\n(~40 s real, shown {dur:.0f} s = {40 / dur:.0f}x faster).  "
            f"ADS1115 + AHT20 streamed.   VOC -> {voc}  (simulated input)")
    fan_on_events.append((T, False))
    vapours.append((T + 0.3, T + dur))
    wait(dur)
    fan_on_events.append((T, True))
    # DECISION
    if not fast:
        shots.append((T, "VOC"))
    col = {"FRESH": (0.4, 1.0, 0.45), "SPOILED": (1.0, 0.4, 0.35), "REJECT": (1.0, 0.8, 0.2)}[outcome]
    caption(T, T + 1.5, f"DECISION -> {decision_txt}", "Provisional policy rule_v0 (EXPERIMENTAL thresholds, not validated):  "
            f"CNN {cnn}  +  VOC {voc}.\nFan back ON: purge to baseline (~60 s) runs while the next fillet is loaded.", col)
    wait(1.5)
    # POSITION_FOR_SORTING
    shots.append((T, "CHUTE"))
    target = ANG[outcome]
    caption(T, T + 1.0, "POSITION_FOR_SORTING", f"Belt stopped, S3 clear -> servo turns the swivel chute to {outcome} "
            f"({target:+.0f}\u00b0) in 0.5 s;\nthat position's microswitch must be made (other two open) before the belt may move.",
            col)
    if target != 0.0:
        chute_move(target, 0.5)
        wait(0.5)
    else:
        wait(1.0)   # already at home: only the REJECT switch check
    # SORTING
    caption(T, T + (X_S3 + FIL_L / 2 + 0.05 - X_VOC) / v, "SORTING", f"SORT(id, token, {outcome}) accepted once.  Belt runs; S3 must block and clear inside its "
            "window;\nfillet drops off the head pulley into the inlet funnel and slides down the chute.", col)
    t_sort = T
    d_belt = (X_HEAD - X_VOC)
    belt_keys.append((T, S))
    fil.key(T, (X_VOC, 0, Z_FIL))
    fil.key(T + d_belt / v, (X_HEAD, 0, Z_FIL))
    T_total = (X_S3 + FIL_L / 2 + 0.05 - X_VOC) / v     # until S3 clear + 50 mm
    T_end = T + T_total
    S_end = S + T_total * v
    drop_path(fil, T + d_belt / v, target)
    T = T_end
    S = S_end
    belt_keys.append((T, S))
    # VERIFYING_OUTPUT
    caption(T, T + 1.5, "VERIFYING_OUTPUT", "Hold 2 s (shown 1.5 s): chute switch still made, no S1/S3 activity.  "
            "Sort result recorded as INFERRED\n(no outlet sensors in this design, D-15).", col)
    wait(1.5)
    # CYCLE_COMPLETE
    caption(T, T + 1.0, "CYCLE_COMPLETE", f"Record {idn} appended (JSON Lines): image, CNN, VOC, decision, outlet.\n"
            "Chute returns to REJECT (home) and its switch is confirmed; ID released.", col)
    if target != 0.0:
        chute_move(0.0, 0.5)
        wait(0.5)
    else:
        wait(1.0)
    shots.append((T, "ISO"))
    BADGES.append((badge_t0, T, f"Fillet {n} of 3   ->  {outcome}"))


# Intro
caption(0.0, 3.0, "INITIALIZING", "Link + firmware check, S1/S3 clear, chute homed to REJECT (0\u00b0), camera exposure/focus "
        "locked,\nmodel warm-up, VOC heaters on + fan purge to a stable baseline (up to 60 min in reality - skipped here).")
wait(3.0)
f1 = Fillet(1, (0.85, 0.28, 0.20))
f2 = Fillet(2, (0.42, 0.33, 0.24))
f3 = Fillet(3, (0.80, 0.42, 0.30))
FILLETS = (f1, f2, f3)
cycle(1, f1, "FRESH", "FRESH", "fresh-side features (VALID)", "FRESH")
cycle(2, f2, "SPOILED", "SPOILED", "spoiled-side features (VALID)", "SPOILED", fast=True)
cycle(3, f3, "REJECT", "FRESH", "spoiled-side features (VALID)", "UNCERTAIN (conflict) -> REJECT", fast=True)
caption(T, T + 3.0, "READY", "Three fillets sorted by the same stop-and-go cycle: FRESH (-40\u00b0), SPOILED (+40\u00b0), "
        "REJECT/HOLD (0\u00b0, home).\nReal cycle ~100 s per fillet (~36 fillets/h); waits are time-compressed as stated in each caption.")
wait(3.0)
END_T = T
scn.frame_start, scn.frame_end = 1, fr(END_T)

# ---------------------------------------------------------------- keyframes from the timeline
for t, s in belt_keys:
    f = fr(t)
    MAP_TOP.default_value = (-s, 0, 0); MAP_TOP.keyframe_insert("default_value", frame=f)
    MAP_BOT.default_value = (s, 0, 0); MAP_BOT.keyframe_insert("default_value", frame=f)
    for p in pulleys:
        p.rotation_euler = (math.pi / 2, s / R_PUL, 0)
        p.keyframe_insert("rotation_euler", frame=f)
for t, a in chute_keys:
    pivot.rotation_euler = (0, 0, math.radians(a))
    pivot.keyframe_insert("rotation_euler", frame=fr(t))

ang, prev_t, prev_on = 0.0, 0.0, True
for t, on in fan_on_events + [(END_T, True)]:
    if prev_on:
        ang += (t - prev_t) * 25.0
    fan.rotation_euler = (0, ang, 0); fan.keyframe_insert("rotation_euler", frame=fr(t))
    prev_t, prev_on = t, on


def step_keys(sock, events, path="default_value"):
    """Constant (step) changes on a socket: events = [(frame, value)] in order."""
    prev = None
    for f, v in events:
        if prev is not None and f > 1:
            sock.default_value = prev
            sock.keyframe_insert(path, frame=f - 1)
        sock.default_value = v
        sock.keyframe_insert(path, frame=f)
        prev = v


def em(m):
    return [n for n in m.node_tree.nodes if n.type == 'EMISSION'][0]


step_keys(em(M_LOAD).inputs[1], [(1, 0.2)] + [(fr(t), 6.0 if on else 0.2) for t, on in load_lamp])
for f0, f1 in flashes:
    show_between(fov, fr(f0), fr(f1))
# vapour: visible only during the VOC exposures
set_hidden(vapour, True, 1)
for f0, f1 in vapours:
    set_hidden(vapour, False, fr(f0))
    set_hidden(vapour, True, fr(f1))
glow = []
for f0, f1 in vapours:
    glow += [(fr(f0), 3.0), (fr(f1), 0.3)]
step_keys(em(M_SENS_GLOW).inputs[1], [(1, 0.3)] + glow)

# camera cuts
shots.sort()
prev = None
for t, name in shots:
    f = fr(t)
    loc, tgt = SHOTS[name]
    if prev is not None and f > 1:
        cam.location, cam_tgt.location = SHOTS[prev]
        cam.keyframe_insert("location", frame=f - 1); cam_tgt.keyframe_insert("location", frame=f - 1)
    cam.location, cam_tgt.location = loc, tgt
    cam.keyframe_insert("location", frame=f); cam_tgt.keyframe_insert("location", frame=f)
    prev = name

# captions
for i, (t0, t1, title, detail, col) in enumerate(CAPTIONS):
    tt = text_obj(f"cap_{i:02d}_title", title, 0.0032, flat(f"cap_{i}_col", col), bold=True, align='LEFT', valign='TOP')
    tt.parent = cam; tt.location = (-0.0500, 0.0285, HUD_Z)
    td = text_obj(f"cap_{i:02d}_detail", detail, 0.00165, M_HUD, align='LEFT', valign='TOP')
    td.parent = tt; td.location = (0, -0.0040, 0)
    show_between(tt, fr(t0), fr(t1))
for i, (t0, t1, body) in enumerate(BADGES):
    b = text_obj(f"badge_{i}", body, 0.0022, flat(f"badge_{i}_col", (1.0, 0.9, 0.5)), bold=True, align='RIGHT', valign='TOP')
    b.parent = cam; b.location = (0.0500, 0.0285, HUD_Z)
    show_between(b, fr(t0), fr(t1))

# ---------------------------------------------------------------- sensor states sampled from the kinematics
beam_ev = {k: [] for k in BEAM}
sw_ev = {k: [] for k in ANG}
for f in range(1, scn.frame_end + 1):
    scn.frame_set(f)
    for k, (x, _) in BEAM.items():
        blk = any(abs(fl.ob.matrix_world.translation.z - Z_FIL) < 0.01 and abs(fl.ob.matrix_world.translation.x - x) < FIL_L / 2
                  for fl in FILLETS)
        if not beam_ev[k] or beam_ev[k][-1][1] != blk:
            beam_ev[k].append((f, blk))
    a = math.degrees(pivot.rotation_euler.z)
    for k, target in ANG.items():
        made = abs(a - target) < 0.5
        if not sw_ev[k] or sw_ev[k][-1][1] != made:
            sw_ev[k].append((f, made))
for k, (x, bm) in BEAM.items():
    step_keys(em(bm).inputs[0], [(f, (1.0, 0.15, 0.05, 1) if b else (0.1, 0.9, 0.3, 1)) for f, b in beam_ev[k]])
    step_keys(em(bm).inputs[1], [(f, 12.0 if b else 3.0) for f, b in beam_ev[k]])
for k, sm in SW_MAT.items():
    bsdf = sm.node_tree.nodes["Principled BSDF"]
    step_keys(bsdf.inputs["Emission Color"], [(f, (0.1, 1.0, 0.2, 1) if m else (0, 0, 0, 1)) for f, m in sw_ev[k]])
    step_keys(bsdf.inputs["Emission Strength"], [(f, 8.0 if m else 0.0) for f, m in sw_ev[k]])
# kinematic animation: LINEAR between keys (fillet stays locked to the belt), CONSTANT for visibility toggles
for act in bpy.data.actions:
    for lay in act.layers:
        for st in lay.strips:
            for cb in st.channelbags:
                for fc in cb.fcurves:
                    ip = 'CONSTANT' if fc.data_path.startswith("hide_") else 'LINEAR'
                    for k in fc.keyframe_points:
                        k.interpolation = ip
scn.frame_set(1)

# ---------------------------------------------------------------- output
im = scn.render.image_settings
im.media_type = 'VIDEO'
im.file_format = 'FFMPEG'
scn.render.ffmpeg.format = 'MPEG4'
scn.render.ffmpeg.codec = 'H264'
scn.render.ffmpeg.constant_rate_factor = 'HIGH'
scn.render.filepath = "//fish_sorter_cycle.mp4"
scn.render.use_file_extension = False
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "fish_sorter_cycle.blend"))
print(f"BUILD OK: {scn.frame_end} frames = {END_T:.1f} s at {FPS} fps")
for t0, t1, title, *_ in CAPTIONS:
    print(f"  {t0:6.2f}-{t1:6.2f}  f{fr(t0)}-{fr(t1)}  {title}")
