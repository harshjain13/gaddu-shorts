"""How-it's-made animation: parts drop in one by one until they are a working machine. Runs inside Blender:

  xvfb-run -a blender -b -P blocky/build.py -- config.json out_frames_dir/ [--preview 1,200,400]

config: {"fps": 24, "res": [576, 1024], "object": "wheelbarrow", "steps": [0.0, 1.9, ...], "final": 6, "duration": 30.0}
"steps" is when each narration line starts; a recipe says which parts arrive on which line. From line "final" on, the
finished machine runs. Everything is modelled here from simple shapes, so we own it.
"""
import json
import math
import random
import sys

import bpy
from mathutils import Vector

PI = math.pi
ARGS = sys.argv[sys.argv.index("--") + 1:]
CFG = json.load(open(ARGS[0]))
OUT = ARGS[1].rstrip("/") + "/"
FPS = CFG.get("fps", 24)
RX, RY = CFG.get("res", [576, 1024])
STEPS = CFG["steps"]
FINAL = CFG["final"]
END = int(round(CFG["duration"] * FPS)) + 1
rng = random.Random(CFG.get("seed", 1))

STEEL, DARK, WOOD, DWOOD = "#c3cad3", "#2c313a", "#c98d4f", "#8a5a30"
RED, BLUE, YELLOW, GREEN, COPPER = "#e5483d", "#2f7de1", "#ffc629", "#35b56a", "#e07b39"
WHITE, STONE, WATER, GOLD = "#f4f4f0", "#a7a39b", "#3aa0e8", "#e8b93a"


def hexcol(c):  # sRGB hex to the linear colour Blender expects
    v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in v) + (1,)


def _set(obj, attr, val):
    try:
        setattr(obj, attr, val)
    except (AttributeError, TypeError):
        pass


bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
    try:
        sc.render.engine = eng
        break
    except TypeError:
        pass
sc.render.resolution_x, sc.render.resolution_y = RX, RY
sc.render.fps = FPS
for k, v in {"taa_render_samples": CFG.get("taa", 8), "use_gtao": True, "gtao_distance": 0.8, "use_soft_shadows": True,
             "use_ssr": True, "shadow_cascade_size": "2048"}.items():
    _set(sc.eevee, k, v)
sc.view_settings.view_transform = "Standard"
sc.render.image_settings.file_format = "PNG"
sc.render.filepath = OUT

_mats = {}


def mat(color, rough=0.45, metal=0.0, emit=0.0, alpha=1.0):
    key = (color, rough, metal, emit, alpha)
    if key not in _mats:
        m = bpy.data.materials.new(f"m{len(_mats)}")
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = hexcol(color)
        b.inputs["Roughness"].default_value = rough
        b.inputs["Metallic"].default_value = metal
        if emit:
            b.inputs["Emission Color"].default_value = hexcol(color)
            b.inputs["Emission Strength"].default_value = emit
        if alpha < 1:
            b.inputs["Alpha"].default_value = alpha
            m.blend_method = "BLEND"
            _set(m, "shadow_method", "NONE")
            _set(m, "show_transparent_back", False)
        _mats[key] = m
    return _mats[key]


# ---------------------------------------------------------------- parts
EXTENT = {}     # line -> corners the camera must also keep in view (for things that move)
PARTS = []      # (object, step, fly-in offset)
CUR = {"step": 0, "from": (0, 0, 3.0)}


def step(n, frm=(0, 0, 3.0)):
    """Parts made after this call arrive on narration line n, flying in from the offset frm."""
    CUR.update({"step": n, "from": frm})


def put(o, m, loc, rot, parent, smooth=True):
    o.data.materials.clear()
    o.data.materials.append(m)
    o.location = loc
    o.rotation_euler = rot
    if parent is not None:
        o.parent = parent
    if smooth:
        for p in o.data.polygons:
            p.use_smooth = True
        _set(o.data, "use_auto_smooth", True)
        _set(o.data, "auto_smooth_angle", 0.7)
    PARTS.append((o, CUR["step"], CUR["from"]))
    return o


def box(size, loc, color, parent=None, rot=(0, 0, 0), bevel=0.04, **kw):
    bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.object
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        b = o.modifiers.new("b", "BEVEL")
        b.width, b.segments = bevel, 2
    return put(o, mat(color, **kw), loc, rot, parent)


AXES = {"x": (0, PI / 2, 0), "y": (PI / 2, 0, 0), "z": (0, 0, 0)}


def cyl(r, h, loc, color, parent=None, axis="z", r2=None, verts=40, rot=None, bevel=0.0, **kw):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, vertices=verts)
    else:
        bpy.ops.mesh.primitive_cone_add(radius1=r, radius2=r2, depth=h, vertices=verts)
    o = bpy.context.object
    if bevel:
        b = o.modifiers.new("b", "BEVEL")
        b.width, b.segments = bevel, 2
        b.limit_method = "ANGLE"
    return put(o, mat(color, **kw), loc, rot or AXES[axis], parent)


def dish(r1, r2, h, loc, color, parent=None, rot=(0, 0, 0), **kw):
    """An open cone, like a funnel."""
    bpy.ops.mesh.primitive_cone_add(radius1=r1, radius2=r2, depth=h, vertices=64, end_fill_type="NOTHING")
    return put(bpy.context.object, mat(color, **kw), loc, rot, parent)


def ring(r, t, loc, color, parent=None, axis="z", **kw):
    bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=t, major_segments=48, minor_segments=12)
    return put(bpy.context.object, mat(color, **kw), loc, AXES[axis], parent)


def tube(r_out, r_in, h, loc, color, parent=None, axis="z", arc=2 * PI, start=0.0, **kw):
    """A pipe. arc < 2 pi leaves it open, so you can see inside."""
    n = 48
    full = arc > 2 * PI - 0.01
    cols = n if full else n + 1
    vs = [(r * math.cos(start + arc * i / n), r * math.sin(start + arc * i / n), z)
          for i in range(cols) for r, z in ((r_out, -h / 2), (r_out, h / 2), (r_in, h / 2), (r_in, -h / 2))]
    fs = []
    for i in range(n):
        a, b = i * 4, ((i + 1) % cols) * 4
        fs += [(a + k, b + k, b + (k + 1) % 4, a + (k + 1) % 4) for k in range(4)]
    if not full:
        fs += [(0, 1, 2, 3), tuple(n * 4 + k for k in (3, 2, 1, 0))]
    me = bpy.data.meshes.new("tube")
    me.from_pydata(vs, [], fs)
    me.update()
    o = bpy.data.objects.new("tube", me)
    sc.collection.objects.link(o)
    return put(o, mat(color, **kw), loc, AXES[axis], parent)


def ball(r, loc, color, parent=None, **kw):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, segments=32, ring_count=16)
    return put(bpy.context.object, mat(color, **kw), loc, (0, 0, 0), parent)


def wire(points, r, color, parent=None, **kw):
    cu = bpy.data.curves.new("wire", "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = r
    cu.bevel_resolution = 3
    sp = cu.splines.new("POLY")
    sp.points.add(len(points) - 1)
    for p, xyz in zip(sp.points, points):
        p.co = (*xyz, 1)
    o = bpy.data.objects.new("wire", cu)
    sc.collection.objects.link(o)
    return put(o, mat(color, **kw), (0, 0, 0), (0, 0, 0), parent, smooth=False)


def coil(r, z0, z1, turns, thick, color, parent=None, axis="z", **kw):
    n = turns * 20
    pts = []
    for i in range(n + 1):
        a, z = 2 * PI * turns * i / n, z0 + (z1 - z0) * i / n
        p = (r * math.cos(a), r * math.sin(a), z)
        pts.append(p if axis == "z" else (p[0], p[2], p[1]) if axis == "y" else (p[2], p[0], p[1]))
    return wire(pts, thick, color, parent, metal=0.8, rough=0.3, **kw)


def rod(a, b, r, color, parent=None, **kw):
    a, b = Vector(a), Vector(b)
    o = cyl(r, (b - a).length, (a + b) / 2, color, parent, verts=16, **kw)
    o.rotation_euler = (b - a).to_track_quat("Z", "Y").to_euler()
    return o


def text(body, size, loc, color, parent=None):
    cu = bpy.data.curves.new("t", "FONT")
    cu.body, cu.size, cu.extrude = body, size, 0.02
    cu.align_x = cu.align_y = "CENTER"
    o = bpy.data.objects.new("t", cu)
    sc.collection.objects.link(o)
    return put(o, mat(color), loc, (PI / 2, 0, 0), parent, smooth=False)


def group(loc=(0, 0, 0), parent=None):
    o = bpy.data.objects.new("group", None)
    sc.collection.objects.link(o)
    o.location = loc
    o.rotation_mode = "XYZ"
    if parent is not None:
        o.parent = parent
    return o


def frame_of(n):
    return int(round(STEPS[min(n, len(STEPS) - 1)] * FPS)) + 1


def linear(o):
    for fc in o.animation_data.action.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


def spin(o, axis, turns_per_s, n=None):
    """Turn o from line n (default: when the machine is finished) to the end."""
    f0, i = frame_of(FINAL if n is None else n) + 8, "xyz".index(axis)
    o.keyframe_insert("rotation_euler", index=i, frame=f0)
    o.rotation_euler[i] += 2 * PI * turns_per_s * (END - f0) / FPS
    o.keyframe_insert("rotation_euler", index=i, frame=END)
    linear(o)


def shake(o, i, amp, period, n=None):
    """Move o back and forth along axis i, returning to rest at both ends."""
    base, f, k = o.location[i], frame_of(FINAL if n is None else n) + 8, 0
    while f <= END:
        o.location[i] = base + amp * (0, 1, 0, -1)[k % 4]
        o.keyframe_insert("location", index=i, frame=f)
        f, k = f + max(1, round(period * FPS / 4)), k + 1


def rock(o, axis, amp, period, n):
    """Swing o from side to side from line n to the end."""
    i, f, k = "xyz".index(axis), frame_of(n) + 8, 0
    base = o.rotation_euler[i]
    while f <= END:
        o.rotation_euler[i] = base + amp * (0, 1, 0, -1)[k % 4]
        o.keyframe_insert("rotation_euler", index=i, frame=f)
        f, k = f + max(1, round(period * FPS / 4)), k + 1


def wheel(r, y, parent, width=0.25, spokes=8, rim=DARK, spoke=STEEL, hub=STEEL):
    """A wheel standing up, facing the camera."""
    ring(r, width / 2, (0, y, 0), rim, parent, "y", rough=0.6)
    ring(r - width * 0.55, width * 0.28, (0, y, 0), spoke, parent, "y", metal=0.6, rough=0.3)
    cyl(r * 0.14, width * 1.3, (0, y, 0), hub, parent, "y", metal=0.6, rough=0.3)
    for i in range(spokes):
        a = 2 * PI * i / spokes
        rod((0, y, 0), ((r - width * 0.5) * math.cos(a), y, (r - width * 0.5) * math.sin(a)), r * 0.028 + 0.015, spoke,
            parent, metal=0.6, rough=0.3)


def gear(r, h, loc, color, parent, axis="y", teeth=14):
    g = group(loc, parent)
    g.rotation_euler = AXES[axis]
    cyl(r, h, (0, 0, 0), color, g, metal=0.5, rough=0.35)
    for i in range(teeth):
        a = 2 * PI * i / teeth
        box((r * 0.2, r * 0.2, h), ((r + r * 0.06) * math.cos(a), (r + r * 0.06) * math.sin(a), 0), color, g,
            rot=(0, 0, a), bevel=0.01, metal=0.5, rough=0.35)
    return g


# ---------------------------------------------------------------- recipes: step(n) = which narration line
def wheelbarrow():
    w = group((-1.5, 0, 0.75))
    step(0)
    wheel(0.68, 0, w, 0.2, 8, spoke=RED, hub=RED)
    step(1, (0, -3, 0))
    cyl(0.07, 1.5, (0, 0, 0), STEEL, w, "y", metal=0.7, rough=0.3)
    step(2, (3, 0, 1))
    for y in (-0.62, 0.62):
        rod((-1.6, y * 0.9, 0.75), (2.7, y * 1.25, 1.35), 0.085, WOOD)
        rod((2.2, y * 1.21, 1.28), (2.75, y * 1.26, 1.36), 0.12, DARK)
    step(3)
    box((2.1, 1.5, 0.1), (0.35, 0, 1.12), GREEN, rot=(0, -0.13, 0))
    for x, lean in ((-0.75, -0.6), (1.45, 0.45)):
        box((0.09, 1.6, 0.75), (x, 0, 1.45 + 0.1 * (x > 0)), GREEN, rot=(0, lean, 0))
    for y, lean in ((-0.8, 0.35), (0.8, -0.35)):
        box((2.3, 0.09, 0.75), (0.35, y, 1.48), GREEN, rot=(lean, -0.13, 0))
    step(4, (0, 0, -2))
    for y in (-0.72, 0.72):
        rod((1.3, y, 1.15), (1.65, y, 0.05), 0.075, STEEL, metal=0.6)
    step(5)
    for _ in range(26):
        ball(rng.uniform(0.16, 0.3), (0.35 + rng.uniform(-0.75, 0.75), rng.uniform(-0.5, 0.5), 1.55 + rng.uniform(0, 0.45)),
             rng.choice(["#8a5a34", "#7a4e2c", "#9b6a40"]), rough=0.9)
    spin(w, "y", -0.5, 5)
    step(7, (-2, 0, 2))
    rod((0.2, 0, 1.6), (0.2, 0, 4.6), 0.06, WOOD)
    box((0.05, 1.9, 1.9), (0.12, 0, 3.5), WHITE, rot=(0, 0.06, 1.15), rough=0.9)


def flour_mill():
    w = group((-1.0, -0.9, 1.7))
    step(0)
    wheel(1.4, 0, w, 0.2, 8, rim=DWOOD, spoke=WOOD, hub=DWOOD)
    step(1, (0, -3, 0))
    for i in range(12):
        a = 2 * PI * i / 12
        box((0.5, 0.75, 0.07), (1.5 * math.cos(a), 0, 1.5 * math.sin(a)), WOOD, w, rot=(0, -a, 0), bevel=0.01)
    step(2, (-4, 0, 0))
    box((6.4, 1.5, 0.3), (0, -0.9, 0.16), WATER, bevel=0.05, rough=0.1, alpha=0.8)
    for i in range(9):
        o = box((0.5, 0.12, 0.04), (-2.8 + i * 0.7, -0.9 + rng.uniform(-0.5, 0.5), 0.34), WHITE, bevel=0)
        shake(o, 0, 0.3, 0.8, 2)
    spin(w, "y", 0.22, 2)
    step(3, (0, 3, 0))
    cyl(0.12, 2.6, (0, 1.2, 0), DWOOD, w, "y")
    gear(0.85, 0.2, (0, 1.7, 0), GOLD, w, "y", 18)
    step(4, (3, 0, 0))
    shaft = group((0.15, 0.8, 0))
    gear(0.36, 0.3, (0, 0, 1.75), COPPER, shaft, "z", 10)
    spin(shaft, "z", 0.6, 4)
    cyl(0.08, 2.0, (0, 0, 2.6), STEEL, shaft, metal=0.6)
    step(5)
    cyl(0.95, 0.32, (0.15, 0.8, 3.05), STONE, rough=0.95, bevel=0.04)
    top = cyl(0.95, 0.34, (0, 0, 3.45), "#c4c0b6", shaft, rough=0.95, bevel=0.04)
    for i in range(6):  # grooves show that the stone turns
        a = 2 * PI * i / 6
        box((0.7, 0.05, 0.02), (0.55 * math.cos(a), 0.55 * math.sin(a), 0.175), "#8b877e", top, rot=(0, 0, a), bevel=0)
    step(6)
    cyl(0.3, 0.6, (0.15, 0.8, 4.4), WOOD, r2=0.75)
    for _ in range(30):
        ball(0.075, (0.15 + rng.uniform(-0.5, 0.5), 0.8 + rng.uniform(-0.5, 0.5), 4.72), "#e9b54d")
    step(7, (0, 0, 0))
    cyl(0.75, 0.5, (1.75, -0.2, 0.55), "#fffaf0", r2=0.08, rough=1)
    for i in range(12):
        ball(0.05, (1.15 + i * 0.03, 0.3 - i * 0.03, 3.0 - i * 0.2), "#fffaf0", rough=1)


def power_station():
    t = group((0.2, 0, 2.6))
    step(0)
    ring(0.75, 0.09, (0, 0, 0), STEEL, t, "x", metal=0.8, rough=0.25)
    cyl(0.2, 0.5, (0, 0, 0), DARK, t, "x")
    step(1, (0, -3, 0))
    for i in range(14):
        a = 2 * PI * i / 14
        box((0.3, 0.05, 0.62), (0, -0.45 * math.sin(a), 0.45 * math.cos(a)), BLUE, t, rot=(a, 0, 0.5), bevel=0.01, metal=0.4)
    step(2, (-3, 0, 0))
    wire([(-1.9, 0, 1.9), (-1.9, 0, 2.6), (-0.5, 0, 2.6)], 0.2, "#dfe5ea", alpha=0.45, rough=0.1)
    for i in range(7):
        p = ball(0.13, (-1.5 + i * 0.16, 0, 2.6 + rng.uniform(-0.06, 0.06)), WHITE, rough=1)
        shake(p, 0, 0.22, 0.5, 2)
    spin(t, "x", 0.9, 2)
    step(3, (3, 0, 0))
    cyl(0.08, 2.0, (0.9, 0, 0), STEEL, t, "x", metal=0.7)
    box((0.9, 0.34, 0.4), (1.7, 0, 0.2), RED, t)
    box((0.9, 0.34, 0.4), (1.7, 0, -0.2), BLUE, t)
    step(4, (0, 0, 2.5))
    for x in (1.5, 1.72, 1.94, 2.16):
        ring(0.72, 0.075, (x + 0.05, 0, 2.6), COPPER, None, "x", metal=0.8, rough=0.3)
    wire([(2.2, 0, 3.3), (2.7, 0, 3.6), (2.7, 0, 4.1)], 0.05, COPPER)
    lamp = ball(0.32, (2.7, 0, 4.4), "#fff0a0", emit=2.5)
    shake(lamp, 2, 0.03, 0.3, 4)
    step(5, (0, 0, 3))
    tube(1.0, 0.92, 1.9, (-1.9, 0, 1.0), "#cfe0ea", alpha=0.35, rough=0.1)
    cyl(0.9, 1.25, (-1.9, 0, 0.68), WATER, alpha=0.55, rough=0.1)
    cyl(1.02, 0.12, (-1.9, 0, 0.06), DARK)
    for i in range(16):
        b = ball(0.07, (-1.9 + rng.uniform(-0.6, 0.6), rng.uniform(-0.75, -0.3), rng.uniform(0.3, 1.2)), WHITE)
        shake(b, 2, 0.2, rng.uniform(0.4, 0.8), 5)
    step(6, (0, 0, 3))
    for x in (-0.4, -0.13, 0.13, 0.4):
        cyl(0.075, 1.0, (-1.9 + x, -0.2, 0.65), "#7dff5a", emit=2.2)


def ferris_wheel():
    w = group((0, 0, 3.0))
    step(0)
    for y in (-0.35, 0.35):
        ring(2.3, 0.06, (0, y, 0), WHITE, w, "y")
        ring(1.95, 0.035, (0, y, 0), WHITE, w, "y")
        for i in range(18):
            a = 2 * PI * i / 18
            rod((0, y, 0), (2.3 * math.cos(a), y, 2.3 * math.sin(a)), 0.02, STEEL, w, metal=0.5)
    step(1, (0, -3, 0))
    cyl(0.2, 1.9, (0, 0, 0), DARK, w, "y", metal=0.6, rough=0.3)
    step(2, (0, 0, -3))
    for y in (-0.85, 0.85):
        for x in (-1.15, 1.15):
            rod((x, y * 1.15, 0), (0, y, 3.05), 0.09, RED)
        rod((-0.6, y * 1.08, 1.45), (0.6, y * 1.08, 1.45), 0.05, RED)
    step(3)
    spin(w, "y", 0.06, 4)
    cols = [YELLOW, BLUE, RED, GREEN, "#a55be0", "#ff8a3c"]
    for i in range(18):
        a = 2 * PI * i / 18
        seat = group((2.3 * math.cos(a), 0, 2.3 * math.sin(a)), w)
        rod((0, -0.36, 0), (0, 0.36, 0), 0.03, DARK, seat)
        box((0.42, 0.6, 0.36), (0, 0, -0.27), cols[i % 6], seat, bevel=0.06)
        box((0.44, 0.45, 0.13), (0, 0, -0.22), "#bfe6ff", seat, bevel=0.02, emit=0.4)
        spin(seat, "y", -0.06, 4)  # cabins stay upright
    step(4, (3, 0, 0))
    for x in (-1.9, 1.9):
        box((0.9, 0.7, 0.55), (x, -0.9, 0.3), DARK)
        cyl(0.13, 0.7, (x + 0.2, -0.9, 0.9), STEEL)
        f = group((x, -1.32, 0.32))
        wheel(0.3, 0, f, 0.09, 6, rim=GOLD, spoke=GOLD, hub=GOLD)
        spin(f, "y", 0.8, 4)


def electric_motor():
    r = group((0, 0, 1.75))
    step(0)
    for k in (-0.05, 0, 0.05):
        wire([(-0.95, 0, -0.06 + k), (-0.95, 0, 0.8 + k), (0.95, 0, 0.8 + k), (0.95, 0, -0.8 - k), (-0.95, 0, -0.8 - k),
              (-0.95, 0, -0.06 + k)], 0.05, COPPER, r, metal=0.8, rough=0.3)
    step(1, (-3, 0, 0))
    cyl(0.07, 4.2, (-0.3, 0, 0), STEEL, r, "x", metal=0.8, rough=0.25)
    for x in (-1.55, 1.45):
        box((0.16, 0.5, 1.75), (x, 0, 0.88), WOOD)
    step(2, (0, 0, 3))
    for y, c, s in ((-1.25, RED, "N"), (1.25, BLUE, "S")):
        box((1.7, 0.45, 0.9), (0, y, 0.5), c)
        text(s, 0.6, (0, y - 0.24, 0.5), WHITE)
    step(3, (3, 0, 0))
    cyl(0.32, 1.3, (2.55, -0.4, 0.4), YELLOW, axis="x", bevel=0.03)
    cyl(0.325, 0.4, (3.05, -0.4, 0.4), DARK, axis="x", bevel=0.03)
    cyl(0.12, 0.15, (3.3, -0.4, 0.4), STEEL, axis="x", metal=0.7)
    wire([(3.35, -0.4, 0.4), (3.55, -0.4, 0.4), (3.55, 0.3, 1.2), (1.95, 0.3, 1.75)], 0.035, RED)
    wire([(1.9, -0.4, 0.4), (1.75, -0.45, 0.9), (1.95, -0.3, 1.75)], 0.035, DARK)
    step(5, (0, -3, 0))
    for s in (0, PI):
        tube(0.24, 0.1, 0.35, (1.95 - 0.3 + 0.3, 0, 0), GOLD, r, "x", arc=PI - 0.35, start=s + 0.17, metal=0.8, rough=0.25)
    spin(r, "x", 0.9, 6)
    step(6, (-3, 0, 0))
    for i in range(4):
        a = PI / 2 * i
        box((0.06, 0.42, 1.0), (-2.45, -0.55 * math.sin(a), 0.55 * math.cos(a)), GREEN, r, rot=(a, 0, 0.45), bevel=0.02)
    cyl(0.16, 0.25, (-2.45, 0, 0), DARK, r, "x")


def loudspeaker():
    step(0)
    cyl(0.95, 0.55, (0, 1.0, 2.2), DARK, axis="y", bevel=0.05, metal=0.6, rough=0.3)
    cyl(0.4, 0.75, (0, 0.65, 2.2), STEEL, axis="y", metal=0.8, rough=0.2)
    m = group((0, 0, 2.2))
    step(1, (0, -3, 0))
    coil(0.5, 0.15, 0.7, 9, 0.035, COPPER, m, "y")
    step(2, (0, -3, 0))
    dish(1.55, 0.45, 1.0, (0, -0.35, 0), "#6b5138", m, rot=(-PI / 2, 0, 0), rough=0.95)
    ball(0.47, (0, 0.05, 0), "#2a2d33", m, rough=0.6)
    step(4, (0, -3, 0))
    ring(1.68, 0.14, (0, -0.85, 2.2), "#15171a", None, "y", rough=0.8)
    tube(1.98, 1.75, 0.16, (0, -0.85, 2.2), STEEL, axis="y", metal=0.7, rough=0.3)
    for i in range(6):
        a = 2 * PI * i / 6 + 0.3
        rod((1.85 * math.cos(a), -0.8, 2.2 + 1.85 * math.sin(a)), (0.9 * math.cos(a), 0.8, 2.2 + 0.9 * math.sin(a)), 0.07,
            STEEL, metal=0.7)
    step(5, (3, 0, 0))
    wire([(0.9, 1.0, 1.9), (2.2, 0.9, 1.4), (2.4, 0.3, 0.6), (2.6, -0.4, 0.45)], 0.05, RED)
    box((0.75, 0.12, 1.35), (2.5, -0.6, 0.72), DARK, rot=(-0.12, 0, 0))
    box((0.64, 0.02, 1.15), (2.5, -0.68, 0.72), "#5ad1ff", rot=(-0.12, 0, 0), bevel=0, emit=0.8)
    shake(m, 1, 0.13, 0.17, 5)
    step(6, (0, 0, 0))
    for i in range(3):
        ring(0.8 + 0.55 * i, 0.025, (0, -1.5 - 0.5 * i, 2.2), YELLOW, None, "y", emit=1.0)


def door_lock():
    z = 2.0
    core = group((0, 0, z))
    xs = [-1.2 + 0.55 * i for i in range(5)]
    cut = [0.12, 0.3, 0.02, 0.24, 0.1]  # how high each bump of the key is
    step(0)
    tube(0.8, 0.3, 3.3, (0, 0, 0), GOLD, core, "x", arc=PI * 1.25, start=PI * 0.88 - PI / 2, metal=0.8, rough=0.25)
    step(1, (0, 3, 0))
    box((3.3, 0.35, 3.0), (0, 0.98, z + 0.55), "#8f9aa8", metal=0.6, rough=0.35)
    box((3.3, 1.3, 0.3), (0, 0.45, z + 2.1), "#8f9aa8", metal=0.6, rough=0.35)
    step(2, (0, 0, 0))
    for x in xs:
        tube(0.17, 0.145, 1.6, (x, -0.05, z + 1.15), "#5b6573", arc=PI, start=0, metal=0.5)
    pins = []
    step(3)
    for x, c in zip(xs, cut):
        g = group((x, -0.05, z - c))
        cyl(0.13, 0.6 + c, (0, 0, 0.5 + (c - 0.6) / 2 + 0.0), RED, g, metal=0.3)
        cyl(0.13, 0.5, (0, 0, 0.8 + c - 0.0 + 0.25 - 0.3 + 0.0), BLUE, g, metal=0.3)
        pins.append((g, c))
    step(4)
    for x, c in zip(xs, cut):
        o = coil(0.1, z + 1.12, z + 1.92, 6, 0.018, STEEL)
        o.location = (x, -0.05, 0)
    step(5, (-4, 0, 0))
    key = group((0, 0, 0), core)
    box((3.4, 0.09, 0.22), (-0.1, -0.05, -0.42), STEEL, key, metal=0.8, rough=0.2, bevel=0.01)
    for x, c in zip(xs, cut):
        cyl(0.2, 0.09, (x, -0.05, -0.36 + c * 0.3), STEEL, key, "y", metal=0.8, rough=0.2, verts=6)
    cyl(0.6, 0.12, (-2.35, -0.05, -0.42), STEEL, key, "y", metal=0.8, rough=0.2)
    f = frame_of(5) + 10
    for g, c in pins:  # the key lifts every pin to the same line
        g.keyframe_insert("location", frame=f)
        g.location[2] += c
        g.keyframe_insert("location", frame=f + 8)
    f = frame_of(6) + 6
    core.keyframe_insert("rotation_euler", frame=f)
    core.rotation_euler[0] = -0.9
    core.keyframe_insert("rotation_euler", frame=f + 12)


def ballpoint_pen():
    p = group((0, 0, 0))
    step(0)
    b = ball(0.42, (0, 0, 0.45), STEEL, p, metal=1.0, rough=0.12)
    step(1)
    tube(0.5, 0.43, 0.35, (0, 0, 0.62), GOLD, p, arc=PI * 1.2, start=-0.3, metal=0.8, rough=0.25)
    tube(0.8, 0.3, 0.5, (0, 0, 1.0), GOLD, p, arc=PI * 1.2, start=-0.3, metal=0.8, rough=0.25)
    step(2, (0, 0, 4))
    tube(0.42, 0.36, 3.2, (0, 0, 2.8), WHITE, p, alpha=0.35, rough=0.1)
    step(3, (0, 0, 4))
    cyl(0.33, 2.6, (0, 0, 2.3), "#1f3fd0", p, rough=0.2)
    cyl(0.3, 0.3, (0, 0, 0.98), "#1f3fd0", p, rough=0.2)
    step(4, (0, 0, 5))
    tube(0.85, 0.72, 3.6, (0, 0, 3.0), RED, p, arc=PI * 1.2, start=-0.3, rough=0.25)
    cyl(0.6, 0.3, (0, 0, 4.9), RED, p, bevel=0.05)
    box((0.2, 0.12, 1.6), (0, 0.98, 4.1), STEEL, p, metal=0.8, rough=0.2)
    f0 = frame_of(5)
    line = []
    n = 60
    for i in range(n + 1):
        x = -1.6 + 3.2 * i / n
        line.append((x, -0.5 + 0.3 * math.sin(i * 0.5), 0.03))
    EXTENT[5] = [(-2.0, -0.9, 0), (3.1, 0.5, 4.9)]
    step(5, (0, 0, 0))
    ink = wire(line, 0.06, "#1f3fd0")
    ink.data.bevel_factor_end = 0.0
    ink.data.keyframe_insert("bevel_factor_end", frame=f0)
    ink.data.bevel_factor_end = 1.0
    ink.data.keyframe_insert("bevel_factor_end", frame=END - FPS)
    linear(ink.data)
    p.keyframe_insert("location", frame=f0)
    p.keyframe_insert("rotation_euler", frame=f0)
    for i in range(0, n + 1, 2):
        f = f0 + 6 + (END - FPS - f0 - 6) * i / n
        p.location = (line[i][0], line[i][1], 0.03)
        p.rotation_euler = (-0.12, 0.3, 0)
        p.keyframe_insert("location", frame=f)
        p.keyframe_insert("rotation_euler", frame=f)
    b.rotation_mode = "XYZ"
    spin(b, "y", 1.0, 5)


def battery():
    def cell(z, r=0.95):
        cyl(r, 0.16, (0, 0, z + 0.08), "#aeb9c4", bevel=0.02, metal=0.7, rough=0.35)
        cyl(r * 0.94, 0.1, (0, 0, z + 0.21), "#cfe4f5", rough=1.0)
        cyl(r, 0.16, (0, 0, z + 0.34), COPPER, bevel=0.02, metal=0.8, rough=0.3)
    cyl_h = 0.42
    step(0)
    cyl(0.95, 0.16, (0, 0, 0.08), "#aeb9c4", bevel=0.02, metal=0.7, rough=0.35)
    step(1)
    cyl(0.9, 0.1, (0, 0, 0.21), "#cfe4f5", rough=1.0)
    for i in range(7):
        a = 2 * PI * i / 7
        o = ball(0.05, (0.93 * math.cos(a), 0.93 * math.sin(a), 0.18), WATER, rough=0.05)
        shake(o, 2, 0.05, 0.9, 1)
    step(2)
    cyl(0.95, 0.16, (0, 0, 0.34), COPPER, bevel=0.02, metal=0.8, rough=0.3)
    step(3, (0, 0, 4))
    for i in range(1, 9):
        cell(i * cyl_h)
    for i in range(3):
        a = 2 * PI * i / 3 + PI / 2
        cyl(0.06, 4.2, (1.13 * math.cos(a), 1.13 * math.sin(a), 2.1), "#d9f2ff", alpha=0.5, rough=0.05)
    step(4, (3, 0, 0))
    wire([(0, 0, 3.82), (0, 0, 4.2), (1.9, 0, 4.2), (1.9, 0, 2.2)], 0.05, RED)
    wire([(0.9, 0, 0.08), (1.9, 0, 0.08), (1.9, 0, 1.4)], 0.05, DARK)
    cyl(0.2, 0.35, (1.9, 0, 1.55), STEEL, metal=0.7)
    step(5, (0, 0, 0))
    ball(0.45, (1.9, 0, 2.05), "#ffe46b", emit=2.5)


def pencil():
    ys = [-0.98 + 0.28 * i for i in range(8)]
    step(0)
    low = [box((4.4, 0.27, 0.2), (0, y, 1.0), "#d79a5b", rough=0.8, bevel=0.012) for y in ys]
    for y in ys:
        box((4.42, 0.12, 0.03), (0, y, 1.095), "#8c5526", rough=0.9, bevel=0)
    step(1, (-5, 0, 0))
    lead = [cyl(0.055, 4.4, (0, y, 1.12), "#2a2c30", axis="x", metal=0.4) for y in ys]
    step(2)
    high = [box((4.4, 0.27, 0.2), (0, y, 1.23), "#d79a5b", rough=0.8, bevel=0.012) for y in ys]
    step(3, (0, 0, 3))
    blade = group((0, 0, 1.9))
    for y in ys[:-1]:
        cyl(0.4, 0.03, (0, y + 0.14, 0), STEEL, blade, "y", metal=0.9, rough=0.15)
    cyl(0.08, 2.4, (0, 0, 0), DARK, blade, "y")
    f = frame_of(3) + 10
    for d, x in ((0, 0), (8, -2.6), (26, 2.6)):
        blade.location[0] = x
        blade.keyframe_insert("location", frame=f + d)
    blade.scale = (1, 1, 1)
    blade.keyframe_insert("scale", frame=f + 27)
    blade.scale = (0, 0, 0)
    blade.keyframe_insert("scale", frame=f + 28)
    spin(blade, "y", 3, 3)
    f = frame_of(4)
    for y, *objs in zip(ys, low, lead, high):  # the eight pencils spread apart
        for o in objs:
            o.keyframe_insert("location", frame=f)
            o.location[1] = y * 1.7
            o.keyframe_insert("location", frame=f + 10)
    for o in low + high + [p[0] for p in PARTS if p[0].dimensions.z < 0.04]:  # the wood becomes the painted pencils
        o.keyframe_insert("scale", frame=f + 12)
        o.scale = (0, 0, 0)
        o.keyframe_insert("scale", frame=f + 13)
    step(4, (0, 0, 0))
    cols = [YELLOW, RED, BLUE, GREEN, "#a55be0", "#ff8a3c", "#ff6fa5", "#23c4c4"]
    for y, c in zip(ys, cols):
        cyl(0.215, 4.0, (0.2, y * 1.7, 1.115), c, axis="x", verts=6, rough=0.25)
        cyl(0.2, 0.55, (-2.07, y * 1.7, 1.115), "#e9bf8b", rot=(0, -PI / 2, 0), r2=0.06, rough=0.9)
        cyl(0.062, 0.18, (-2.43, y * 1.7, 1.115), "#2a2c30", rot=(0, -PI / 2, 0), r2=0.005)


def microwave():
    step(0)
    cyl(0.42, 1.0, (1.55, 0.2, 1.7), COPPER, metal=0.8, rough=0.3)
    for i in range(6):
        box((1.15, 1.0, 0.05), (1.55, 0.2, 1.3 + i * 0.16), STEEL, metal=0.8, rough=0.25, bevel=0.01)
    cyl(0.17, 0.5, (1.55, 0.2, 2.4), WHITE, rough=0.3)
    cyl(0.2, 0.14, (1.55, 0.2, 2.62), RED)
    step(1)
    box((4.7, 2.4, 0.12), (0, 0.2, 0.3), "#dfe3e8", metal=0.4, rough=0.35)
    box((4.7, 2.4, 0.12), (0, 0.2, 3.1), "#dfe3e8", metal=0.4, rough=0.35)
    box((4.7, 0.12, 2.8), (0, 1.4, 1.7), "#c9ced5", metal=0.4, rough=0.35)
    for x in (-2.3, 0.85, 2.3):
        box((0.12, 2.4, 2.8), (x, 0.2, 1.7), "#dfe3e8", metal=0.4, rough=0.35)
    for x in (-1.9, 1.9):
        cyl(0.16, 0.24, (x, -0.6, 0.12), DARK)
    plate = group((-0.72, 0.1, 0.55))
    step(2, (0, -4, 0))
    cyl(1.05, 0.08, (0, 0, 0), "#bfe6ff", plate, alpha=0.6, rough=0.1)
    ring(1.05, 0.05, (0, 0, 0.03), "#bfe6ff", plate, rough=0.1)
    step(3, (0, -4, 0))
    cyl(0.85, 0.12, (0, 0, 0.12), "#d79a4b", plate, rough=0.8, bevel=0.03)
    cyl(0.74, 0.06, (0, 0, 0.2), "#ffcf4a", plate, rough=0.5)
    for i in range(7):
        a = 2 * PI * i / 6
        cyl(0.14, 0.04, (0.48 * math.cos(a) * (i < 6), 0.48 * math.sin(a) * (i < 6), 0.24), "#c0392b", plate, rough=0.5)
    spin(plate, "z", 0.25, 3)
    step(4, (-4, 0, 0))
    for x, w in ((-2.2, 0.3), (0.72, 0.3)):
        box((w, 0.12, 2.9), (x, -1.08, 1.7), DARK, rough=0.3)
    for z in (0.38, 3.02):
        box((3.1, 0.12, 0.28), (-0.74, -1.08, z), DARK, rough=0.3)
    for i in range(15):
        box((0.025, 0.03, 2.4), (-1.95 + i * 0.173, -1.06, 1.7), DARK, bevel=0)
    for i in range(14):
        box((2.7, 0.03, 0.025), (-0.74, -1.06, 0.6 + i * 0.17), DARK, bevel=0)
    cyl(0.07, 1.8, (0.72, -1.32, 1.7), STEEL, metal=0.8, rough=0.2)
    step(5, (0, -3, 0))
    box((1.38, 0.1, 2.9), (1.62, -1.08, 1.7), DARK, rough=0.3)
    box((1.05, 0.04, 0.42), (1.62, -1.15, 2.72), "#0f2a1c", bevel=0)
    text("0:30", 0.36, (1.62, -1.19, 2.72), "#5dff9b")
    for i in range(9):
        box((0.27, 0.06, 0.27), (1.27 + (i % 3) * 0.35, -1.15, 2.1 - (i // 3) * 0.36), "#d9dee4")
    box((1.0, 0.06, 0.32), (1.62, -1.15, 0.85), GREEN)


def toilet():
    step(0)
    pipe = [(0, 0, 1.75), (0, 0, 1.0)]
    pipe += [(0.42 - 0.42 * math.cos(a * PI / 8), 0, 1.0 - 0.42 * math.sin(a * PI / 8)) for a in range(1, 9)]
    pipe += [(1.26 - 0.42 * math.cos(a * PI / 8), 0, 1.15 + 0.42 * math.sin(a * PI / 8)) for a in range(0, 9)]
    pipe += [(1.68, 0, 0.05)]
    wire(pipe, 0.26, "#f3f7fa", alpha=0.55, rough=0.08)
    step(1)
    wire([p for p in pipe[1:11] if p[2] <= 1.0], 0.21, "#1f8fe0", rough=0.1)
    step(2)
    dish(0.45, 1.25, 1.1, (0, 0, 2.25), WHITE, rough=0.15)
    cyl(0.95, 0.06, (0, 0, 2.38), "#7cc8f2", rough=0.05)
    ring(1.2, 0.15, (0, 0, 2.85), WOOD, rough=0.4)
    step(3)
    box((3.4, 0.16, 5.4), (0.4, 1.75, 2.7), "#7fb7b0", rough=0.8)
    for z in range(1, 6):
        box((3.4, 0.02, 0.03), (0.4, 1.66, z * 0.95), "#e8f4f2", bevel=0)
    box((2.0, 0.9, 1.1), (0, 1.15, 4.6), WHITE, bevel=0.08, rough=0.2)
    wire([(0, 1.2, 4.1), (0, 1.2, 3.3), (0, 0.95, 2.95), (0, 0.8, 2.75)], 0.13, GOLD, metal=0.8, rough=0.25)
    step(4)
    rod((0.6, 1.0, 5.25), (1.5, 0.75, 5.25), 0.05, DARK)
    chain = group((1.5, 0.75, 5.2))
    for i in range(13):
        ring(0.075, 0.022, (0, 0, -0.12 - i * 0.14), GOLD, chain, "y" if i % 2 else "x", metal=0.8, rough=0.25)
    cyl(0.1, 0.42, (0, 0, -2.15), RED, chain, rough=0.3)
    step(5, (0, 0, 0))
    shake(chain, 2, 0.2, 1.6, 5)
    for i in range(16):
        a = 2 * PI * i / 16
        d = ball(0.1, (0.85 * math.cos(a), 0.85 * math.sin(a), 2.6), "#4fb4f0", rough=0.05)
        shake(d, 2, 0.16, 0.5 + 0.02 * i, 5)


def bubble_wrap():
    film, curtain = "#cfeaff", "#ff8fbb"
    step(0)
    box((3.6, 3.6, 0.05), (0, 0, 0.3), curtain, alpha=0.75, rough=0.1, bevel=0)
    for i in range(7):
        ring(0.1, 0.025, (-1.5 + i * 0.5, 1.72, 0.34), STEEL, metal=0.8, rough=0.2)
    step(1)
    box((3.6, 3.6, 0.05), (0, 0, 0.42), curtain, alpha=0.6, rough=0.1, bevel=0)
    step(2, (-4, 0, 1))
    roller = group((0, 0, 1.0))
    cyl(0.5, 3.8, (0, 0, 0), "#ff6a3d", roller, "y", emit=0.5, rough=0.4)
    cyl(0.12, 4.6, (0, 0, 0), DARK, roller, "y")
    f = frame_of(2) + 12
    end = max(frame_of(3), f + 14)
    for x, k in ((-1.7, f), (1.7, end)):
        roller.location[0] = x
        roller.keyframe_insert("location", frame=k)
    roller.keyframe_insert("scale", frame=end + 1)
    roller.scale = (0, 0, 0)
    roller.keyframe_insert("scale", frame=end + 5)
    step(3, (0, 0, 0))
    for i in range(9):
        for j in range(9):
            b = ball(0.19, (-1.6 + i * 0.4, -1.6 + j * 0.4, 0.44), "#e6f6ff", rough=0.05)
            b.scale[2] = 0.7
    step(4, (0, 3, 0))
    box((3.8, 0.14, 3.6), (0, 2.1, 1.9), "#f0c9a0", rough=0.9)
    for i in range(9):
        for j in range(8):
            b = ball(0.17, (-1.6 + i * 0.4, 2.0, 0.6 + j * 0.4), "#e6f6ff", rough=0.05)
            b.scale[1] = 0.6
    step(5, (0, 0, 4))
    box((2.1, 1.5, 1.5), (0, -0.1, 1.45), "#3f6fb5", bevel=0.05, rough=0.4)
    box((1.9, 0.05, 0.5), (0, -0.87, 1.8), "#dfe3e8", bevel=0.01)
    for i in range(10):
        box((0.1, 0.04, 0.1), (-0.8 + i * 0.18, -0.91, 1.88 - 0.17 * (i % 2)), (RED, YELLOW, GREEN)[i % 3], bevel=0, emit=0.8)
    step(6, (0, 0, 3))
    box((2.4, 1.8, 1.75), (0, -0.1, 1.45), film, alpha=0.3, rough=0.05, bevel=0.05)
    for i in range(6):
        for j in range(5):
            b = ball(0.16, (-1.0 + i * 0.4, -1.02, 0.7 + j * 0.38), "#e6f6ff", alpha=0.6, rough=0.05)
            b.scale[1] = 0.6
        for j in range(4):
            b = ball(0.16, (-1.0 + i * 0.4, -0.75 + j * 0.42, 2.34), "#e6f6ff", alpha=0.6, rough=0.05)
            b.scale[2] = 0.6


def zipper():
    n, gap, pitch = 17, 0.75, 0.26
    rows = []
    for side in (-1, 1):
        step(0 if side < 0 else 1, (side * 3, 0, 0))
        for i in range(n):
            z = 0.7 + i * pitch + (pitch / 2 if side > 0 else 0)
            g = group((side * gap, 0, z))
            box((0.95, 0.08, pitch + 0.02), (side * 0.72, 0.03, 0), BLUE, g, bevel=0, rough=0.9)
            box((0.42, 0.2, 0.12), (side * 0.1, 0, 0), GOLD, g, bevel=0.03, metal=0.8, rough=0.25)
            ball(0.1, (-side * 0.06, 0, 0), GOLD, g, metal=0.8, rough=0.25)
            rows.append((g, side, z))
    slide = group((0, 0, 0.55))
    step(2, (0, -3, 0))
    box((0.95, 0.12, 0.8), (0, -0.2, 0), STEEL, slide, metal=0.8, rough=0.2, bevel=0.05)
    box((0.95, 0.12, 0.8), (0, 0.24, 0), STEEL, slide, metal=0.8, rough=0.2, bevel=0.05)
    box((0.22, 0.4, 0.3), (0, 0.02, 0.3), STEEL, slide, metal=0.8, rough=0.2)
    step(3, (0, -3, 0))
    ring(0.15, 0.045, (0, -0.36, 0.1), RED, slide, "y", metal=0.3, rough=0.3)
    box((0.36, 0.08, 1.0), (0, -0.42, -0.5), RED, slide, bevel=0.04, rough=0.3)
    top = 0.7 + n * pitch
    f0, f1 = frame_of(4) + 6, max(frame_of(5) - 2, frame_of(4) + 30)

    def travel(a, b, z0, z1):  # the slider runs from z0 to z1 and the teeth follow it
        for f, z in ((a, z0), (b, z1)):
            slide.location[2] = z
            slide.keyframe_insert("location", frame=f)
        for g, side, z in rows:
            f = a + (b - a) * (z - z0) / (z1 - z0)
            shut = z1 > z0
            for k, x in ((-5, gap if shut else 0.12), (3, 0.12 if shut else gap)):
                g.location[0] = side * x
                g.keyframe_insert("location", index=0, frame=f + k)

    travel(f0, f1, 0.55, top)
    a, k = frame_of(5) + 20, 1
    while a + 30 < END:  # open and shut until the end
        travel(a, a + 24, *((top, 0.55) if k % 2 else (0.55, top)))
        a, k = a + 34, k + 1
    for g, side, z in rows:
        g.location[0] = side * gap


def pendulum_clock():
    z, y = 2.75, 0.3
    step(0)
    for x in (-1.75, 1.75):
        box((0.22, 0.5, 5.5), (x, 1.0, 2.8), DWOOD)
    for h in (0.12, 5.5):
        box((4.0, 0.9, 0.24), (0, 1.0, h), WOOD)
    train = group((0, y, z))
    cyl(0.32, 0.8, (0, 0.2, 0), WOOD, train, "y")
    for k in range(5):
        ring(0.33, 0.03, (0, -0.1 + k * 0.13, 0), "#efe3c0", train, "y")
    load = group((0, 0, 0))
    x = 1.3  # the cord runs over a pulley, so the weight hangs clear of the pendulum
    rod((0, y + 0.1, z + 0.33), (x, y + 0.1, z + 0.33), 0.03, "#efe3c0")
    cyl(0.16, 0.14, (x - 0.02, y + 0.1, z + 0.18), STEEL, axis="y", metal=0.7, rough=0.3)
    rod((x + 0.14, y + 0.1, z + 0.2), (x + 0.14, y + 0.1, 1.95), 0.03, "#efe3c0", load)
    cyl(0.33, 0.8, (x + 0.14, y + 0.1, 1.6), DARK, load, metal=0.7, rough=0.3, bevel=0.05)
    ring(0.1, 0.035, (x + 0.14, y + 0.1, 2.05), STEEL, load, "y")
    step(1, (0, -3, 0))
    gear(0.85, 0.12, (0, -0.35, 0), GOLD, train, "y", 24)
    pinion = group((0, y, z + 1.2))
    gear(0.27, 0.16, (0, -0.35, 0), COPPER, pinion, "y", 8)
    step(2, (3, 0, 0))
    cyl(0.62, 0.08, (0, 0.05, 0), GOLD, pinion, "y", metal=0.6, rough=0.3)
    for i in range(16):
        a = 2 * PI * i / 16
        cyl(0.09, 0.3, (0.7 * math.cos(a), 0.05, 0.7 * math.sin(a)), GOLD, pinion, rot=(0, PI / 2 - a, 0),
            r2=0.01, verts=8, metal=0.6)
    step(3, (0, 0, 3))
    arm = group((0, y + 0.05, z + 2.3))
    cyl(0.12, 0.5, (0, 0, 0), DARK, arm, "y")
    for s in (-1, 1):
        rod((0, 0, 0), (s * 0.68, 0, -0.42), 0.08, RED, arm)
        rod((s * 0.68, 0, -0.42), (s * 0.5, 0, -0.66), 0.07, RED, arm)
    rock(arm, "y", 0.1, 1.0, 3)
    for g, turns in ((pinion, 0.12), (train, -0.03)):
        spin(g, "y", turns, 3)
    f = frame_of(3) + 8
    load.keyframe_insert("location", frame=f)
    load.location[2] -= 0.8
    load.keyframe_insert("location", frame=END)
    linear(load)
    load.location[2] = 0
    step(4, (0, 0, -3))
    rod((0, 0.45, 0), (0, 0.45, -4.0), 0.045, STEEL, arm, metal=0.7)
    cyl(0.5, 0.14, (0, 0.45, -4.2), GOLD, arm, "y", metal=0.8, rough=0.2, bevel=0.04)
    step(5, (0, -4, 0))
    tube(1.3, 0.95, 0.1, (0, -0.55, z), WHITE, axis="y", rough=0.4)
    for i in range(12):
        a = 2 * PI * i / 12
        box((0.07 if i % 3 else 0.12, 0.05, 0.26), (1.13 * math.sin(a), -0.63, z + 1.13 * math.cos(a)), DARK,
            rot=(0, a, 0), bevel=0)
    for length, thick, turns, start in ((0.65, 0.08, 0.01, -1.0), (0.95, 0.055, 0.12, 0.6)):
        hand = group((0, -0.72, z))
        hand.rotation_euler[1] = start
        rod((0, 0, -0.15), (0, 0, length), thick, "#1b1d22", hand)
        spin(hand, "y", turns, 5)
    cyl(0.12, 0.2, (0, -0.72, z), RED, axis="y")


def camera():
    def tree(loc, k, parent=None):
        g = group(loc, parent)
        cyl(0.13 * abs(k), 0.8 * abs(k), (0, 0, 0.4 * k), DWOOD, g)
        for i, r in enumerate((0.75, 0.6, 0.4)):
            cyl(r * abs(k), 0.8 * abs(k), (0, 0, (1.0 + i * 0.5) * k), GREEN, g, r2=0.05, rot=(PI if k < 0 else 0, 0, 0))
        return g
    x0, x1, z = -0.4, 2.6, 1.6
    step(0)
    for h in (0.15, 3.05):
        box((x1 - x0, 2.2, 0.12), ((x0 + x1) / 2, 0.2, h), DARK)
    box((x1 - x0, 0.12, 2.9), ((x0 + x1) / 2, 1.25, z), "#1b1d22")
    box((0.12, 2.2, 2.9), (x1, 0.2, z), DARK)
    for s in (-1, 1):  # the front wall, with room for the hole
        box((0.12, 2.2, 1.25), (x0, 0.2, z + s * 0.83), DARK)
        box((0.12, 0.9, 0.42), (x0, 0.2 + s * 0.65, z), DARK)
    plug = box((0.12, 0.42, 0.42), (x0, 0.2, z), DARK, bevel=0)
    plug.keyframe_insert("scale", frame=frame_of(1) + 1)
    plug.scale = (0, 0, 0)
    plug.keyframe_insert("scale", frame=frame_of(1) + 2)
    step(1, (0, 0, 0))
    ring(0.24, 0.06, (x0 - 0.05, 0.2, z), YELLOW, None, "x", emit=1.0)
    step(2, (0, 0, 3))
    tree((-3.0, 0.2, 0.05), 1.15)
    step(2, (0, 0, 0))
    tree((x1 - 0.3, 0.2, 2.45), -0.62)
    for a, b in ((2.75, 0.95), (0.3, 2.5)):  # light goes in straight lines, so the picture is upside down
        wire([(-3.0, 0.2, a), (x0, 0.2, z), (x1 - 0.35, 0.2, b)], 0.025, YELLOW, emit=2.0)
    step(3, (-3, 0, 0))
    cyl(0.62, 0.7, (x0 - 0.4, 0.2, z), DARK, axis="x", metal=0.4, rough=0.3)
    ring(0.6, 0.07, (x0 - 0.76, 0.2, z), STEEL, None, "x", metal=0.8, rough=0.2)
    lens = ball(0.5, (x0 - 0.72, 0.2, z), "#8fd8ff", rough=0.02)
    lens.scale[0] = 0.35
    step(4, (0, -3, 0))
    box((0.06, 1.9, 2.3), (x1 - 0.12, 0.2, z), "#d9dee4", metal=0.7, rough=0.3)
    step(5, (0, 0, 2))
    box((0.8, 0.8, 0.4), (1.1, 0.2, 3.3), DARK)
    cyl(0.18, 0.22, (2.1, 0.2, 3.2), RED, rough=0.3)
    flash = box((0.12, 0.6, 0.28), (0.68, 0.2, 3.3), "#fffbe0", emit=4.0)
    shake(flash, 0, 0.02, 0.4, 5)


def elevator():
    top = 5.6
    car = group((0, 0, 0.35))
    step(0)
    box((2.5, 1.7, 0.16), (0, 0, 0), WOOD, car)
    for x in (-0.16, 0.16):  # the passenger
        box((0.27, 0.3, 0.55), (x, -0.2, 0.36), "#2b2f38", car, bevel=0.02)
        box((0.09, 0.02, 0.11), (x * 0.65, -0.44, 1.58), DARK, car, bevel=0)
        box((0.18, 0.26, 0.55), (x * 2.65, -0.2, 0.92), "#3b3f45", car, bevel=0.02)
    box((0.64, 0.34, 0.6), (0, -0.2, 0.93), "#3b3f45", car, bevel=0.02)
    box((0.5, 0.46, 0.48), (0, -0.2, 1.5), "#f0c9a0", car, bevel=0.02)
    cyl(0.23, 0.42, (0, -0.2, 1.95), DARK, car)
    cyl(0.37, 0.05, (0, -0.2, 1.76), DARK, car)
    step(1, (0, 0, 4))
    for s in (-1, 1):
        box((0.22, 0.5, top), (s * 1.95, 0.2, top / 2), STEEL, metal=0.6, rough=0.35)
        for i in range(17):
            box((0.24, 0.36, 0.15), (s * 1.78, 0.2, 0.35 + i * 0.3), STEEL,
                rot=(0, s * 0.5, 0), bevel=0.01, metal=0.6, rough=0.35)
    box((4.3, 0.7, 0.28), (0, 0.2, top + 0.1), DWOOD)
    step(2, (0, 0, 3))
    for x in (-1.12, 1.12):
        box((0.12, 0.3, 2.3), (x, 0.35, 1.2), DWOOD, car)
    box((2.36, 0.3, 0.16), (0, 0.35, 2.36), DWOOD, car)
    low, high = 0.35, 2.45
    rope = group((0, 0.35, top))
    rope.scale[2] = top - low - 2.4
    cyl(0.06, 1.0, (0, 0, -0.5), "#e2c98f", rope, rough=0.9)
    f0, f1 = frame_of(2) + 14, max(frame_of(3), frame_of(2) + 30)
    for f, z in ((f0, low), (f1, high)):
        car.location[2], rope.scale[2] = z, top - z - 2.4
        car.keyframe_insert("location", frame=f)
        rope.keyframe_insert("scale", frame=f)
    step(3, (0, -3, 0))
    hooks = []
    for s in (-1, 1):
        g = group((s * 1.0, 0.1, 2.2), car)
        box((0.7, 0.2, 0.17), (s * 0.35, 0, 0), RED, g, bevel=0.03)
        cyl(0.12, 0.3, (0, 0, 0), DARK, g, "y")
        g.rotation_euler[1] = s * 1.15  # folded down while the rope pulls
        hooks.append((g, s))
    step(4, (3, 0, 1))
    cut = frame_of(4) + 16
    axe = group((0.35, -0.15, top - 0.35))
    box((0.5, 0.07, 0.42), (0, 0, 0), STEEL, axe, metal=0.8, rough=0.2)
    rod((0.1, 0, 0), (1.6, 0, 0.35), 0.06, WOOD, axe)
    for f, k in ((cut, 1.0), (cut + 3, 0.25)):
        rope.scale[2] = (top - high - 2.4) * k
        rope.keyframe_insert("scale", frame=f)
    for f, z in ((cut + 1, high), (cut + 5, high - 0.32), (cut + 7, high - 0.27), (cut + 9, high - 0.32)):
        car.location[2] = z
        car.keyframe_insert("location", frame=f)
    for g, s in hooks:
        g.keyframe_insert("rotation_euler", frame=cut + 1)
        g.rotation_euler[1] = s * 0.12
        g.keyframe_insert("rotation_euler", frame=cut + 4)


RECIPES = {f.__name__.replace("_", "-"): f for f in (wheelbarrow, flour_mill, power_station, ferris_wheel, electric_motor,
                                                     loudspeaker, door_lock, ballpoint_pen, battery, pencil, microwave, toilet,
                                                     bubble_wrap, zipper, pendulum_clock, camera, elevator)}
RECIPES[CFG["object"]]()

# ---------------------------------------------------------------- how parts arrive
sc.frame_set(1)  # recipes have set keyframes: measure everything in its resting place
BOUNDS = {}  # line -> (low corner, high corner) of everything on stage by then
lo, hi = Vector((9, 9, 9)), Vector((-9, -9, -9))
for n in range(len(STEPS)):
    for o, s, _ in PARTS:
        if s == n:
            for c in o.bound_box:
                p = o.matrix_world @ Vector(c)
                lo = Vector(map(min, lo, p))
                hi = Vector(map(max, hi, p))
    for p in map(Vector, EXTENT.get(n, [])):
        lo, hi = Vector(map(min, lo, p)), Vector(map(max, hi, p))
    BOUNDS[n] = (lo.copy(), hi.copy())

stagger = {}
for o, s, frm in PARTS:
    if s == 0:  # on screen from the very first frame
        continue
    i = stagger[s] = stagger.get(s, -1) + 1
    total = sum(1 for p in PARTS if p[1] == s)
    f0 = frame_of(s) + int(i * min(1.0, 10 / total))
    end = o.scale.copy()
    animated = o.animation_data and o.animation_data.action and any(
        fc.data_path == "location" for fc in o.animation_data.action.fcurves)
    if any(frm) and not animated:
        home = o.location.copy()
        # frm is in world directions; undo the parent's turn
        d = Vector(frm)
        if o.parent:
            d = o.parent.matrix_world.to_3x3().inverted_safe() @ d
        for f, k in ((f0, 1.0), (f0 + 7, -0.03), (f0 + 10, 0.0)):
            o.location = home + d * k
            o.keyframe_insert("location", frame=f)
    keys = ((f0 - 1, 0.0), (f0, 0.6), (f0 + 5, 1.0)) if any(frm) else ((f0 - 1, 0.0), (f0, 0.05), (f0 + 5, 1.12), (f0 + 8, 1.0))
    for f, k in keys:
        o.scale = end * k
        o.keyframe_insert("scale", frame=f)

# ---------------------------------------------------------------- stage, light, camera
BACKS = ["#ffd166", "#7fd1c7", "#ff9f80", "#9db8ff", "#c5a3ff", "#8fd694"]
back = CFG.get("back") or BACKS[sum(map(ord, CFG["object"])) % len(BACKS)]
w = bpy.data.worlds.new("w")
sc.world = w
w.use_nodes = True
nt = w.node_tree
soft = nt.nodes["Background"]
soft.inputs[0].default_value = (1, 1, 1, 1)
soft.inputs[1].default_value = 0.45
seen = nt.nodes.new("ShaderNodeBackground")  # the camera sees the colour, the parts are lit by neutral white
seen.inputs[0].default_value = hexcol(back)
path = nt.nodes.new("ShaderNodeLightPath")
mix = nt.nodes.new("ShaderNodeMixShader")
nt.links.new(path.outputs["Is Camera Ray"], mix.inputs[0])
nt.links.new(soft.outputs[0], mix.inputs[1])
nt.links.new(seen.outputs[0], mix.inputs[2])
nt.links.new(mix.outputs[0], nt.nodes["World Output"].inputs["Surface"])

lo, hi = BOUNDS[len(STEPS) - 1]
radius = max(abs(lo.x), abs(hi.x), abs(lo.y), abs(hi.y)) * 1.12 + 0.3
cyl(radius, 0.3, (0, 0, -0.15), WHITE, verts=96, bevel=0.06, rough=0.7)
cyl(radius * 1.04, 0.22, (0, 0, -0.38), DARK, verts=96, bevel=0.05, rough=0.6)

bpy.ops.object.light_add(type="SUN", rotation=(0.75, -0.25, -0.5))
bpy.context.object.data.energy = 2.6
bpy.context.object.data.angle = 0.15
bpy.ops.object.light_add(type="SUN", rotation=(1.1, 0.3, 1.1))
bpy.context.object.data.energy = 0.9
_set(bpy.context.object.data, "use_shadow", False)

cam_data = bpy.data.cameras.new("cam")
cam_data.sensor_fit = "VERTICAL"
cam_data.sensor_height = 36
cam_data.lens = 45
cam = bpy.data.objects.new("cam", cam_data)
sc.collection.objects.link(cam)
sc.camera = cam
cam.rotation_mode = "QUATERNION"
TAN_V = 18 / 45
TAN_H = TAN_V * RX / RY


def framing(n):
    a, b = BOUNDS[n]
    c = (a + b) / 2
    r = math.hypot(max(abs(a.x - c.x), abs(b.x - c.x)), 0.6 * (b.y - a.y) / 2)
    half_h = (b.z - a.z) / 2 + 0.25 * (b.y - a.y) / 2
    return c, max(r / TAN_H * 1.12, half_h / (TAN_V * 0.42), 3.2)


cen, dist = framing(0)
az = -0.55
for f in range(1, END + 1):
    n = max(i for i in range(len(STEPS)) if frame_of(i) <= f)
    want_c, want_d = framing(n)
    cen, dist = cen.lerp(want_c, 0.13), dist + (want_d - dist) * 0.13
    since = (f - frame_of(FINAL)) / FPS
    az = -0.5 + 0.9 * (0.5 - 0.5 * math.cos(2 * PI * f / FPS / 11))
    el = 0.3 + 0.05 * math.sin(f / FPS * 0.6)
    punch = 1 - 0.07 * math.exp(-max(f - frame_of(n), 0) / 4) if n else 1
    d = dist * punch * (1 + 0.05 * min(max(since, 0), 1))
    pos = cen + Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el))) * d
    aim = cen - Vector((0, 0, d * TAN_V * 0.24))  # leaves the lower part of the picture free for captions
    cam.location = pos
    cam.rotation_quaternion = (aim - pos).to_track_quat("-Z", "Y")
    cam.keyframe_insert("location", frame=f)
    cam.keyframe_insert("rotation_quaternion", frame=f)

# confetti for the "congratulations" line
f0 = frame_of(FINAL)
c, d = framing(FINAL)
for i in range(70):
    bpy.ops.mesh.primitive_plane_add(size=0.035 * d)
    o = bpy.context.object
    o.data.materials.append(mat(rng.choice([RED, BLUE, YELLOW, GREEN, "#a55be0", "#ff6fa5"]), emit=0.3))
    x, y = rng.uniform(-0.28, 0.28) * d, rng.uniform(-0.35, 0.1) * d
    late = rng.uniform(0, 12)
    o.scale = (0, 0, 0)
    o.keyframe_insert("scale", frame=f0 - 1)
    o.scale = (1, 0.6, 1)
    o.keyframe_insert("scale", frame=f0)
    o.location = (c.x + x, c.y + y, c.z + d * 0.42 + late * 0.02 * d)
    o.keyframe_insert("location", frame=f0)
    o.rotation_euler = [rng.uniform(0, 6) for _ in range(3)]
    o.keyframe_insert("rotation_euler", frame=f0)
    o.location = (c.x + x * 1.2, c.y + y, c.z - d * 1.2)
    o.keyframe_insert("location", frame=f0 + FPS * 3 + late)
    o.rotation_euler = [rng.uniform(8, 25) for _ in range(3)]
    o.keyframe_insert("rotation_euler", frame=f0 + FPS * 3 + late)
    linear(o)

sc.frame_start, sc.frame_end = 1, END
print(f"BUILD: {CFG['object']}, {len(PARTS)} parts, {END} frames", flush=True)
if "--preview" in ARGS:
    for fr in [int(v) for v in ARGS[ARGS.index("--preview") + 1].split(",")]:
        sc.frame_set(fr)
        sc.render.filepath = f"{OUT}preview_{fr:04d}.png"
        bpy.ops.render.render(write_still=True)
else:
    bpy.ops.render.render(animation=True)
