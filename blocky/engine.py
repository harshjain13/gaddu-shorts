"""Blocky 3D animation engine. Runs inside Blender:

  xvfb-run -a blender -b -P blocky/engine.py -- storyboard.json out_frames_dir/

The storyboard (made by shorts/blocky_main.py) has timed shots; this builds the set, blocky characters and
cameras, keyframes every action, and renders a PNG sequence with EEVEE.
"""
import json
import math
import random
import sys

import bpy

PI = math.pi
ARGS = sys.argv[sys.argv.index("--") + 1:]
SB = json.load(open(ARGS[0]))
OUT = ARGS[1].rstrip("/") + "/"
FPS = SB.get("fps", 24)
RX, RY = SB.get("res", [720, 1280])
rng = random.Random(SB.get("seed", 1))

COLORS = {
    "red": "#d63a3a", "blue": "#2f6fd6", "navy": "#1f2d4d", "green": "#3aa55a", "yellow": "#f2c230",
    "orange": "#f08a24", "purple": "#8a4fd6", "pink": "#f06aa8", "white": "#f2f2f2", "black": "#1b1b1b",
    "grey": "#8a8f98", "brown": "#7a4b2a", "teal": "#2aa6a0", "maroon": "#7a1f2b", "gold": "#e0b73a",
    "skin_light": "#f5cfa0", "skin_tan": "#e0a36b", "skin_brown": "#a8693f", "skin_yellow": "#f7d34a",
}


def hexcol(c):
    c = COLORS.get(c, c)
    if not isinstance(c, str) or not c.startswith("#") or len(c) != 7:
        c = "#8a8f98"
    return tuple(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)) + (1,)


# ---------------------------------------------------------------- scene setup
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


def _set(obj, attr, val):
    try:
        setattr(obj, attr, val)
    except (AttributeError, TypeError):
        pass


_set(sc.eevee, "taa_render_samples", SB.get("taa", 6))
_set(sc.eevee, "use_soft_shadows", True)
_set(sc.eevee, "use_gtao", True)
_set(sc.eevee, "gtao_distance", 1.2)
_set(sc.eevee, "shadow_cube_size", "1024")
_set(sc.eevee, "shadow_cascade_size", "2048")
sc.view_settings.view_transform = "Standard"
_set(sc.view_settings, "look", "Medium High Contrast")
sc.render.image_settings.file_format = "PNG"
sc.render.filepath = OUT

_mats = {}


def mat(color, rough=0.6, emit=0.0, grunge=0.0):
    key = (color, rough, emit, grunge)
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(f"m{len(_mats)}")
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = hexcol(color)
    b.inputs["Roughness"].default_value = rough
    if emit:
        b.inputs["Emission Color" if "Emission Color" in b.inputs else "Emission"].default_value = hexcol(color)
        b.inputs["Emission Strength"].default_value = emit
    if grunge:
        # concrete / dirt look: world-space noise darkens the colour and bumps the surface
        tc = nt.nodes.new("ShaderNodeNewGeometry")
        nz = nt.nodes.new("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 0.45
        nz.inputs["Detail"].default_value = 10.0
        nt.links.new(tc.outputs["Position"], nz.inputs["Vector"])
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        c0 = hexcol(color)
        ramp.color_ramp.elements[0].color = tuple(v * (1 - 0.55 * grunge) for v in c0[:3]) + (1,)
        ramp.color_ramp.elements[1].color = c0
        ramp.color_ramp.elements[0].position = 0.35
        ramp.color_ramp.elements[1].position = 0.65
        nt.links.new(nz.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.25 * grunge
        nt.links.new(nz.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    _mats[key] = m
    return m


_unit = None


def _unit_cube():
    global _unit
    if _unit is None:
        import bmesh
        me = bpy.data.meshes.new("unitcube")
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(None)
        _unit = me
    return _unit


def box(name, size, loc, color, parent=None, rough=0.6, emit=0.0, rot=(0, 0, 0), grunge=0.0):
    o = bpy.data.objects.new(name, _unit_cube())
    sc.collection.objects.link(o)
    o.scale = size
    if parent is not None:
        o.parent = parent
    o.location = loc
    o.rotation_euler = rot
    o.material_slots[0].link = "OBJECT"
    o.material_slots[0].material = mat(color, rough, emit, grunge)
    return o


def cyl(name, r, h, loc, color, parent=None, verts=24, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, vertices=verts)
    o = bpy.context.object
    o.name = name
    if parent is not None:
        o.parent = parent
    o.location = loc
    o.rotation_euler = rot
    o.data.materials.append(mat(color))
    return o


def empty(name, loc, parent=None):
    o = bpy.data.objects.new(name, None)
    sc.collection.objects.link(o)
    if parent is not None:
        o.parent = parent
    o.location = loc
    return o


def world(color, strength=1.0):
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = hexcol(color)
    bg.inputs[1].default_value = strength


def sun(rot=(0.75, 0.2, 0.6), energy=3.0):
    bpy.ops.object.light_add(type="SUN", rotation=rot)
    s = bpy.context.object
    s.data.energy = energy
    s.data.angle = 0.15
    return s


def area(loc, size, energy):
    bpy.ops.object.light_add(type="AREA", location=loc)
    a = bpy.context.object
    a.data.size = size
    a.data.energy = energy
    return a


# ---------------------------------------------------------------- sets
EXTRA_SPOTS = []  # (x, y, facing) where background characters can stand


def set_office():
    world("#dfe6ee", 0.45)
    box("floor", (40, 40, 0.1), (0, 0, -0.05), "#4f5a6b", rough=0.9)
    box("backwall", (40, 0.3, 8), (0, 9, 4), "#e9ecef")
    box("lwall", (0.3, 40, 8), (-11, 0, 4), "#dde2e8")
    box("rwall", (0.3, 40, 8), (11, 0, 4), "#dde2e8")
    box("ceiling", (40, 40, 0.1), (0, 0, 6.2), "#f4f4f4")
    for i in range(-3, 4):
        box(f"window{i}", (2.2, 0.05, 2.4), (i * 3, 8.84, 3.4), "#9fd3ff", emit=1.2)
    for x in (-6, -2, 2, 6):
        for y in (-2, 2, 6):
            box(f"lamp{x}{y}", (2.4, 0.4, 0.05), (x, y, 6.12), "#ffffff", emit=3)
    for row, y in enumerate((3.2, 6.0)):
        for x in (-6.5, -3.2, 0, 3.2, 6.5):
            box("desk", (2.4, 1.1, 0.08), (x, y, 1.05), "#f7f7f7", rough=0.4)
            for dx in (-1.1, 1.1):
                box("dleg", (0.08, 1.0, 1.0), (x + dx, y, 0.5), "#cfd3d8")
            box("monitor", (0.9, 0.06, 0.6), (x, y + 0.2, 1.5), "#151515", rough=0.2)
            box("stand", (0.1, 0.1, 0.25), (x, y + 0.25, 1.15), "#2a2a2a")
            EXTRA_SPOTS.append((x + rng.uniform(-0.4, 0.4), y + 0.9, 0.0))
    sun((0.9, 0.1, 0.5), 1.6)
    area((0, -2, 5.8), 10, 250)


def set_classroom():
    world("#efe9dc", 0.45)
    box("floor", (40, 40, 0.1), (0, 0, -0.05), "#b98a5c", rough=0.7)
    box("backwall", (40, 0.3, 8), (0, 9, 4), "#f1e7c9")
    box("lwall", (0.3, 40, 8), (-10, 0, 4), "#e8ddbd")
    box("rwall", (0.3, 40, 8), (10, 0, 4), "#e8ddbd")
    box("board", (8, 0.1, 2.8), (0, 8.8, 3.4), "#2f5d3a", rough=0.9)
    box("boardframe", (8.3, 0.08, 3.1), (0, 8.86, 3.4), "#7a4b2a")
    for i, x in enumerate((-7, 7)):
        box(f"win{i}", (0.05, 3, 2.2), (x * 1.42, 3, 3.2), "#bfe4ff", emit=1.0)
    for y in (2.8, 5.2):
        for x in (-5, -2.5, 0, 2.5, 5):
            box("sdesk", (1.4, 0.9, 0.07), (x, y, 0.9), "#c79a62")
            for dx in (-0.6, 0.6):
                box("sleg", (0.07, 0.8, 0.9), (x + dx, y, 0.45), "#5a5a5a")
            EXTRA_SPOTS.append((x, y + 0.8, 0.0))
    box("tdesk", (2.6, 1.2, 1.1), (5, 7, 0.55), "#8b5a2b")
    sun((0.8, 0.3, -0.6), 2.5)
    area((0, -1, 6), 10, 220)


def set_street():
    world("#8fc6ff", 0.8)
    box("road", (60, 8, 0.1), (0, 4, -0.05), "#3c3f44", rough=0.9)
    for x in range(-28, 30, 4):
        box("stripe", (2, 0.2, 0.02), (x, 4, 0.01), "#f2f2f2")
    box("walk", (60, 4, 0.3), (0, -1, 0.0), "#b8b2a7")
    box("walk2", (60, 4, 0.3), (0, 10, 0.0), "#b8b2a7")
    palette = ["#e07a5f", "#f2cc8f", "#81b29a", "#9a8cff", "#f4a261", "#e9c46a", "#7fb3d5"]
    for i, x in enumerate(range(-24, 26, 6)):
        h = rng.uniform(6, 14)
        b = box("bld", (5.4, 5, h), (x, 15, h / 2), palette[i % len(palette)])
        for wz in range(2, int(h) - 1, 2):
            for wx in (-1.6, 0, 1.6):
                box("bw", (0.8, 0.05, 1.0), (x + wx, 12.47, wz), "#cfe8ff", emit=0.4)
    for x in (-7, 7):
        cyl("pole", 0.08, 4, (x, -2.4, 2), "#555555")
        box("lampbox", (0.6, 0.4, 0.2), (x, -2.2, 4), "#eeeeee", emit=2)
    for x in (-12, 12):
        box("car", (3.2, 1.6, 1.0), (x, 4.5, 0.7), rng.choice(palette))
        box("carTop", (1.8, 1.5, 0.7), (x - 0.2, 4.5, 1.5), "#bfe4ff", rough=0.2)
    for i in range(8):
        EXTRA_SPOTS.append((rng.uniform(-9, 9), rng.uniform(-2.5, -1.5) + 12.0 * (i % 2), 0.0))
    sun((0.8, 0.2, 0.7), 3.0)


def set_home():
    world("#f3e6da", 0.45)
    box("floor", (40, 40, 0.1), (0, 0, -0.05), "#a7744a", rough=0.6)
    box("rug", (6, 4, 0.02), (0, 2.5, 0.01), "#c0392b")
    box("backwall", (40, 0.3, 8), (0, 8, 4), "#f6d7b0")
    box("lwall", (0.3, 40, 8), (-9, 0, 4), "#efcfa5")
    box("rwall", (0.3, 40, 8), (9, 0, 4), "#efcfa5")
    box("sofa", (4.2, 1.4, 0.9), (0, 5.8, 0.45), "#3d5a80")
    box("sofaback", (4.2, 0.4, 1.0), (0, 6.6, 1.2), "#3d5a80")
    box("tvstand", (3, 0.8, 0.6), (-5.5, 4, 0.3), "#5c4033")
    box("tv", (2.6, 0.12, 1.5), (-5.5, 4.2, 1.45), "#111111", rough=0.15)
    box("pot", (0.6, 0.6, 0.6), (6, 6.5, 0.3), "#b5651d")
    box("plant", (1.0, 1.0, 1.6), (6, 6.5, 1.4), "#2e8b57")
    box("window", (3, 0.05, 2.2), (3.5, 7.84, 3.2), "#bfe4ff", emit=1.4)
    box("frame", (1.4, 0.05, 1.0), (-2, 7.84, 3.5), "#ffd166")
    for x in (-1.2, 1.2):
        EXTRA_SPOTS.append((x, 5.2, 0.0))
    sun((0.9, 0.2, 0.9), 2.5)
    area((0, 0, 6), 9, 200)


def set_gym():
    world("#dfe3e8", 0.45)
    box("floor", (40, 40, 0.1), (0, 0, -0.05), "#2b2b2b", rough=0.95)
    box("backwall", (40, 0.3, 8), (0, 9, 4), "#c9ced6")
    box("mirror", (14, 0.05, 2.6), (0, 8.83, 2.2), "#d9eefa", rough=0.05)
    box("lwall", (0.3, 40, 8), (-10, 0, 4), "#bfc5cf")
    box("rwall", (0.3, 40, 8), (10, 0, 4), "#bfc5cf")
    for x in (-6, -3, 0, 3, 6):
        box("rack", (2.2, 0.6, 0.9), (x, 7.6, 0.45), "#444444")
        for dx in (-0.7, 0, 0.7):
            cyl("db", 0.18, 0.5, (x + dx, 7.6, 1.05), "#111111", rot=(0, PI / 2, 0))
    for x in (-6, 6):
        box("tread", (1.2, 2.6, 0.4), (x, 3.5, 0.2), "#1e1e1e")
        box("treadbar", (1.2, 0.1, 1.4), (x, 4.7, 1.0), "#666666")
    for x in (-4, -1.5, 1.5, 4):
        EXTRA_SPOTS.append((x, 5.5, 0.0))
    sun((0.9, 0.1, 0.4), 2.0)
    area((0, 0, 6), 12, 260)


def set_restaurant():
    world("#f5e9d6", 0.45)
    box("floor", (40, 40, 0.1), (0, 0, -0.05), "#d9c3a5", rough=0.7)
    box("backwall", (40, 0.3, 8), (0, 9, 4), "#e7a85f")
    box("lwall", (0.3, 40, 8), (-10, 0, 4), "#e9b97a")
    box("rwall", (0.3, 40, 8), (10, 0, 4), "#e9b97a")
    box("counter", (8, 1.2, 1.2), (0, 7.4, 0.6), "#7a4b2a")
    box("menu", (4, 0.05, 1.4), (0, 8.83, 3.6), "#1b1b1b")
    for x in (-6, -2.5, 2.5, 6):
        for y in (3.2,):
            cyl("table", 0.9, 0.08, (x, y, 1.0), "#f2f2f2")
            cyl("tleg", 0.08, 1.0, (x, y, 0.5), "#555555")
            EXTRA_SPOTS.append((x + 0.9, y + 0.4, 0.0))
    sun((0.9, 0.2, 0.6), 2.2)
    area((0, 0, 6), 10, 220)


SETS = {"office": set_office, "classroom": set_classroom, "street": set_street, "home": set_home,
        "gym": set_gym, "restaurant": set_restaurant}
# ---------------------------------------------------------------- cinematic (mystery) sets
CINEMA = SB.get("mode") == "cinema"
LIGHTS = []        # [light, base_energy] that flicker / go out
EMERG = []         # red emergency lights, off until lights_out
LANDMARK = {"loc": (0, 20, 5), "doors": [], "glow": [], "behind": None}
CROWD_ZONE = None  # (x0, x1, y0, y1) where the crowd stands, all facing the landmark (+y)
MAIN_Y = 0.0
CAM_BOUNDS = {"ymin": -1e9, "zmax": 1e9}  # indoor sets keep the camera inside the walls

if CINEMA:
    _set(sc.eevee, "use_bloom", True)
    _set(sc.eevee, "bloom_intensity", 0.06)
    _set(sc.eevee, "bloom_threshold", 0.9)
    _set(sc.eevee, "use_volumetric_lights", True)
    _set(sc.eevee, "volumetric_start", 0.5)
    _set(sc.eevee, "volumetric_end", 70.0)
    _set(sc.eevee, "volumetric_tile_size", "8")
    _set(sc.eevee, "volumetric_samples", 32)
    _set(sc.eevee, "use_volumetric_shadows", False)
    _set(sc.view_settings, "look", "High Contrast")


def light(kind, loc, energy, color="#ffffff", size=0.5, rot=(0, 0, 0), spot_deg=60, flicker=True):
    bpy.ops.object.light_add(type=kind, location=loc, rotation=rot)
    o = bpy.context.object
    o.data.energy = energy
    o.data.color = hexcol(color)[:3]
    if kind in ("POINT", "SPOT"):
        o.data.shadow_soft_size = size
    if kind == "AREA":
        o.data.size = size
    if kind == "SPOT":
        o.data.spot_size = math.radians(spot_deg)
        o.data.spot_blend = 0.6
    if flicker:
        LIGHTS.append([o, energy])
    return o


def fog(density, color="#9aa6b8", aniso=0.3):
    w = sc.world
    vs = w.node_tree.nodes.new("ShaderNodeVolumeScatter")
    vs.inputs["Color"].default_value = hexcol(color)
    vs.inputs["Density"].default_value = density
    vs.inputs["Anisotropy"].default_value = aniso
    w.node_tree.links.new(vs.outputs[0], w.node_tree.nodes["World Output"].inputs["Volume"])


def emerg(loc):
    o = light("POINT", loc, 0.0, "#ff2a1a", 0.4, flicker=False)
    EMERG.append(o)
    box("emergbox", (0.5, 0.2, 0.25), (loc[0], loc[1], loc[2] + 0.3), "#ff3020", emit=0.0)


def set_grand_hall():
    global CROWD_ZONE
    world("#20242b", 0.12)
    fog(0.02, "#a9b4c4")
    box("floor", (70, 90, 0.1), (0, 10, -0.05), "#6b6d70", rough=0.85, grunge=1.0)
    for x in (-17, 17):
        box("wall", (1, 90, 34), (x, 10, 17), "#55585d", rough=0.95, grunge=1.0)
        for y in range(-6, 26, 6):
            box("pillar", (2.0, 2.0, 34), (x * 0.92, y, 17), "#4a4d52", rough=0.9, grunge=1.0)
    box("ceiling", (40, 90, 1), (0, 10, 34), "#2a2c30", grunge=1.0)
    box("backwall", (40, 1, 34), (0, 25, 17), "#4b4e54", rough=0.95, grunge=1.0)
    # two giant doors with light leaking around them
    for i, x in enumerate((-2.6, 2.6)):
        parts = [(box(f"door{i}", (5.0, 0.8, 15), (x, 24.4, 7.5), "#3f8f6e", rough=0.45, grunge=0.6), x)]
        for gx in (-1.5, 0, 1.5):
            parts.append((box("groove", (0.3, 0.1, 14), (x + gx, 23.95, 7.5), "#24543f"), x + gx))
        parts.append((box("bar", (4.6, 0.1, 0.35), (x, 23.95, 9.5), "#24543f"), x))
        LANDMARK["doors"].append((parts, 1 if x > 0 else -1))
    box("frame", (11, 0.6, 0.8), (0, 24.2, 15.4), "#2b2d31")
    LANDMARK["behind"] = box("beyond", (10, 0.2, 15), (0, 25.6, 7.5), "#fff3d6", emit=0.0)
    LANDMARK["leak"] = box("leak", (0.12, 0.05, 15), (0, 23.98, 7.5), "#fff3d6", emit=4.0)
    light("AREA", (0, 14, 18), 2500, "#bfd0e6", 10, rot=(-0.9, 0, 0))
    LANDMARK["glow"].append(LANDMARK["behind"])
    LANDMARK["loc"] = (0, 24, 7.5)
    for x in (-9, 0, 9):
        for y in (-2, 10, 20):
            light("AREA", (x, y, 30), 500, "#cfdcff", 8)
    light("SPOT", (0, 2, 26), 11000, "#dfe8ff", 1.0, rot=(0.12, 0, 0), spot_deg=28)
    for x in (-15, 15):
        emerg((x, 22, 10))
    CROWD_ZONE = (-13, 13, -2.0, 14.0)


def set_corridor():
    CAM_BOUNDS.update(ymin=-5.0, zmax=4.0, xmax=2.4)
    world("#111316", 0.15)
    fog(0.03, "#8e98a6")
    L = 70
    box("floor", (6, L, 0.1), (0, L / 2 - 6, -0.05), "#5d5f62", rough=0.8, grunge=1.0)
    box("ceil", (6, L, 0.2), (0, L / 2 - 6, 4.6), "#3a3c40", grunge=1.0)
    for x in (-2.9, 2.9):
        box("wall", (0.3, L, 4.6), (x, L / 2 - 6, 2.3), "#8a8c8e", rough=0.9, grunge=1.0)
        box("stripe", (0.32, L, 0.25), (x, L / 2 - 6, 1.0), "#3f5f78", grunge=0.5)
    for i, y in enumerate(range(-4, 40, 7)):
        box("lamp", (1.4, 0.4, 0.06), (0, y, 4.48), "#fff6e0", emit=6)
        light("POINT", (0, y, 3.6), 180, "#ffe9c8", 0.4)
        side = -1 if i % 2 else 1
        box("doorL", (0.1, 1.4, 2.6), (2.75 * side, y + 3, 1.3), "#2e3a44", grunge=0.6)
    box("enddoor", (1.8, 0.2, 2.8), (0, 34.5, 1.4), "#7a1c1c", rough=0.5, grunge=0.6)
    box("exit", (0.9, 0.1, 0.3), (0, 34.3, 3.2), "#ff3b2f", emit=8)
    LANDMARK["behind"] = box("crack", (1.0, 0.05, 2.6), (0.0, 34.38, 1.35), "#fff3d6", emit=0.0)
    LANDMARK["glow"].append(LANDMARK["behind"])
    LANDMARK["loc"] = (0, 34.5, 1.6)
    emerg((2.4, 30, 4.0))
    emerg((-2.4, 10, 4.0))


def set_forest():
    world("#0b1220", 0.35)
    fog(0.035, "#7c8ea8", 0.5)
    box("ground", (120, 120, 0.2), (0, 30, -0.1), "#1f3324", rough=1.0, grunge=1.0)
    box("path", (2.4, 60, 0.02), (0, 18, 0.01), "#4a3b2a", rough=1.0, grunge=1.0)
    for _ in range(140):
        x = rng.uniform(-30, 30)
        if abs(x) < 3.2:
            continue
        y = rng.uniform(-8, 60)
        h = rng.uniform(5, 11)
        box("trunk", (0.7, 0.7, h), (x, y, h / 2), "#3b2a1e", grunge=1.0)
        for k in range(rng.randint(2, 3)):
            s_ = rng.uniform(2.2, 3.6) - k * 0.6
            box("leaf", (s_, s_, 1.6), (x, y, h - 0.4 + k * 1.3), rng.choice(["#1d3b26", "#23472c", "#172f20"]),
                grunge=1.0)
    box("cabin", (5, 4, 3.2), (0, 30, 1.6), "#4a3426", grunge=1.0)
    box("roof", (6, 5, 0.6), (0, 30, 3.5), "#2a1d16", grunge=1.0)
    w_ = box("cabinwin", (1.2, 0.1, 0.9), (1.2, 27.95, 1.8), "#ffcf7a", emit=4)
    box("cabindoor", (1.0, 0.1, 2.0), (-1.0, 27.95, 1.0), "#1a120d")
    LANDMARK["glow"].append(w_)
    LANDMARK["loc"] = (0, 28, 1.8)
    light("POINT", (1.2, 27.2, 1.8), 120, "#ffb54a", 1.0)
    sun((0.9, 0.0, -2.4), 0.35).data.color = hexcol("#9db8ff")[:3]
    box("moon", (2.5, 2.5, 2.5), (-14, 80, 34), "#e8f0ff", emit=6)
    light("SPOT", (0, -4, 14), 4000, "#9fb5ff", 1.0, rot=(0.6, 0, 0), spot_deg=55)


def set_shore():
    world("#3a4048", 0.5)
    fog(0.05, "#b9c0c8", 0.2)
    box("sand", (80, 14, 0.4), (0, -2, -0.2), "#8d8574", rough=1.0, grunge=1.0)
    box("water", (200, 200, 0.1), (0, 105, -0.25), "#1b2a33", rough=0.08)
    for _ in range(18):
        x, y = rng.uniform(-20, 20), rng.uniform(1, 4)
        if abs(x) > 3:
            sz = rng.uniform(0.6, 1.6)
            box("rock", (sz, sz, sz * 0.7), (x, y, sz * 0.3), "#3d3f42", grunge=1.0)
    box("pier", (2.0, 22, 0.3), (0, 15, 0.2), "#4b3a2a", grunge=1.0)
    for y in range(5, 26, 3):
        for x in (-0.9, 0.9):
            box("post", (0.25, 0.25, 2.0), (x, y, -0.5), "#2f241a")
    box("tower", (2.2, 2.2, 12), (0, 40, 6), "#d9d4cc", grunge=1.0)
    lamp = box("beacon", (1.6, 1.6, 1.2), (0, 40, 12.6), "#fff2c2", emit=10)
    LANDMARK["glow"].append(lamp)
    LANDMARK["loc"] = (0, 40, 8)
    light("POINT", (0, 39, 12.6), 3000, "#ffe9a8", 1.0)
    sun((0.8, 0.0, 0.3), 1.2).data.color = hexcol("#c8d2dc")[:3]
    light("AREA", (0, -3, 10), 900, "#dfe6ee", 12)


def set_school_hall():
    global CROWD_ZONE
    CAM_BOUNDS.update(ymin=-7.0, zmax=4.6, xmax=5.0)
    world("#151922", 0.2)
    fog(0.02, "#9aa6b8")
    L = 60
    box("floor", (12, L, 0.1), (0, L / 2 - 8, -0.05), "#7d7a72", rough=0.35, grunge=0.8)
    box("ceil", (12, L, 0.2), (0, L / 2 - 8, 5.2), "#444850", grunge=1.0)
    for x in (-6, 6):
        box("wall", (0.3, L, 5.2), (x, L / 2 - 8, 2.6), "#b9b3a3", grunge=1.0)
        for y in range(-6, 36, 1):
            box("locker", (0.4, 0.92, 2.2), (x * 0.95, y, 1.1), rng.choice(["#2f5f8a", "#2b5680", "#36678f"]),
                rough=0.4, grunge=0.6)
    for y in range(-4, 36, 6):
        box("tube", (0.3, 2.4, 0.06), (0, y, 5.08), "#f4fbff", emit=5)
        light("POINT", (0, y, 4.2), 170, "#e6f2ff", 0.5)
    box("backwall", (12, 0.3, 5.2), (0, 36, 2.6), "#a8a294", grunge=1.0)
    d = box("classdoor", (2.0, 0.2, 3.0), (0, 35.8, 1.5), "#6b4a2b", grunge=0.6)
    box("doorwin", (0.6, 0.05, 0.8), (0, 35.68, 2.2), "#111", emit=0.0)
    LANDMARK["behind"] = box("doorglow", (0.6, 0.04, 0.8), (0, 35.66, 2.2), "#ff4030", emit=0.0)
    LANDMARK["glow"].append(LANDMARK["behind"])
    LANDMARK["loc"] = (0, 35.8, 2.0)
    for y in (8, 24):
        emerg((5.4, y, 4.6))
    CROWD_ZONE = (-4.8, 4.8, 4.0, 20.0)


def set_backrooms():
    CAM_BOUNDS.update(ymin=-10.0, zmax=3.5)
    world("#2a2617", 0.25)
    fog(0.025, "#d8cf9a")
    box("carpet", (80, 80, 0.1), (0, 20, -0.05), "#8f8456", rough=1.0, grunge=1.0)
    box("ceil", (80, 80, 0.2), (0, 20, 4.0), "#d8d2a8", grunge=0.5)
    for _ in range(46):
        x, y = rng.uniform(-24, 24), rng.uniform(3, 48)
        if abs(x) < 2.5 and y < 30:
            continue
        if rng.random() < 0.5:
            box("w", (rng.uniform(3, 9), 0.3, 4.0), (x, y, 2.0), "#cbbd73", rough=0.9, grunge=1.0)
        else:
            box("w", (0.3, rng.uniform(3, 9), 4.0), (x, y, 2.0), "#cbbd73", rough=0.9, grunge=1.0)
    for x in range(-20, 22, 5):
        for y in range(-4, 48, 5):
            box("panel", (1.2, 1.2, 0.05), (x, y, 3.88), "#fffbe6", emit=3.5)
    for x in (-8, 0, 8):
        for y in (0, 12, 24, 36):
            light("AREA", (x, y, 3.8), 260, "#fff4c8", 4)
    box("endwall", (8, 0.3, 4.0), (0, 32, 2.0), "#cbbd73", grunge=1.0)
    box("doorway", (1.4, 0.32, 2.4), (0, 32, 1.2), "#050505", rough=1.0)
    LANDMARK["behind"] = box("eyes", (0.5, 0.05, 0.08), (0, 31.8, 1.9), "#ffffff", emit=0.0)
    LANDMARK["glow"].append(LANDMARK["behind"])
    LANDMARK["loc"] = (0, 32, 1.6)


def sign(text, loc, rot, size=0.9, color="#ffffff"):
    cu = bpy.data.curves.new("sign", "FONT")
    cu.body = text[:14].upper()
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.size = size
    cu.extrude = 0.03
    o = bpy.data.objects.new("signtxt", cu)
    sc.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = rot
    o.data.materials.append(mat(color, 0.5))
    return o


BRIGHT = {"v": False}


def shop(x, y, face, name, col):
    """A two-storey shop; face = direction its front looks: 'x+', 'x-' or 'y-'."""
    w, d, h = 6.0, 5.0, 7.5
    if face == "y-":
        box("shop", (w, d, h), (x, y, h / 2), col, grunge=0.35)
        box("roof", (w + 0.6, d + 0.6, 0.8), (x, y, h + 0.4), "#9c3b2e", grunge=0.4)
        fy = y - d / 2 - 0.02
        box("door", (1.4, 0.1, 2.4), (x, fy, 1.2), "#5a3a22")
        for wx in (-1.9, 1.9):
            box("win", (1.4, 0.1, 1.4), (x + wx, fy, 1.6), "#bfe6ff", emit=0.4)
            box("win2", (1.2, 0.1, 1.2), (x + wx, fy, 5.2), "#bfe6ff", emit=0.3)
        for i in range(8):
            box("awn", (0.75, 1.0, 0.12), (x - 2.62 + i * 0.75, fy - 0.45, 3.1), "#d94b3b" if i % 2 else "#f4efe6",
                rot=(0.35, 0, 0))
        box("board", (4.2, 0.12, 0.9), (x, fy - 0.05, 3.9), "#2b2420")
        sign(name, (x, fy - 0.14, 3.9), (PI / 2, 0, 0), 0.62, "#ffe9a8")
    else:
        sgn = 1 if face == "x+" else -1
        box("shop", (d, w, h), (x, y, h / 2), col, grunge=0.35)
        box("roof", (d + 0.6, w + 0.6, 0.8), (x, y, h + 0.4), "#9c3b2e", grunge=0.4)
        fx = x + sgn * (d / 2 + 0.02)
        box("door", (0.1, 1.4, 2.4), (fx, y, 1.2), "#5a3a22")
        for wy in (-1.9, 1.9):
            box("win", (0.1, 1.4, 1.4), (fx, y + wy, 1.6), "#bfe6ff", emit=0.4)
            box("win2", (0.1, 1.2, 1.2), (fx, y + wy, 5.2), "#bfe6ff", emit=0.3)
        for i in range(8):
            box("awn", (1.0, 0.75, 0.12), (fx + sgn * 0.45, y - 2.62 + i * 0.75, 3.1),
                "#3b6fd9" if i % 2 else "#f4efe6", rot=(0, -0.35 * sgn, 0))
        box("board", (0.12, 4.2, 0.9), (fx + sgn * 0.05, y, 3.9), "#2b2420")
        sign(name, (fx + sgn * 0.14, y, 3.9), (PI / 2, 0, sgn * PI / 2), 0.62, "#ffe9a8")


def set_town():
    global CROWD_ZONE
    BRIGHT["v"] = True
    _set(sc.view_settings, "look", "Medium High Contrast")
    world("#9fcfff", 0.35)
    _set(sc.eevee, "use_bloom", False)
    nt = sc.world.node_tree  # camera sees a bright sky; the scene is lit more softly
    lp = nt.nodes.new("ShaderNodeLightPath")
    sky = nt.nodes.new("ShaderNodeBackground")
    sky.inputs[0].default_value = hexcol("#7fc0ff")
    sky.inputs[1].default_value = 1.0
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    nt.links.new(nt.nodes["Background"].outputs[0], mix.inputs[1])
    nt.links.new(sky.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], nt.nodes["World Output"].inputs["Surface"])
    box("ground", (120, 120, 0.2), (0, 10, -0.1), "#8fae6a", rough=0.9, grunge=0.5)
    box("plaza", (18, 30, 0.04), (0, 10, 0.01), "#c2b59f", rough=0.8, grunge=0.45)
    names = (SB.get("signs") or []) + ["BAKERY", "CHAI", "BOOKS", "TOYS", "SWEETS", "TAILOR"]
    cols = ["#f2c14e", "#9ad1a8", "#f28f79", "#a7c7e7", "#e6b0d6", "#f6e3b4"]
    for i, y in enumerate((2, 10, 18)):
        shop(-11.5, y, "x+", names[i * 2], cols[i * 2])
        shop(11.5, y, "x-", names[i * 2 + 1], cols[i * 2 + 1])
    box("tower", (5, 5, 20), (0, 30, 10), "#c9a77c", grunge=0.8)
    box("towertop", (6, 6, 1.2), (0, 30, 20.6), "#9c3b2e")
    box("spire", (3.6, 3.6, 3.6), (0, 30, 23), "#9c3b2e", rot=(0, 0, PI / 4))
    face = box("clock", (3.2, 0.2, 3.2), (0, 27.4, 15), "#fffaf0", emit=0.3)
    box("hand1", (0.2, 0.1, 1.3), (0, 27.25, 15.5), "#1b1b1b")
    box("hand2", (1.0, 0.1, 0.2), (0.45, 27.25, 15), "#1b1b1b")
    box("towerdoor", (1.8, 0.1, 3), (0, 27.45, 1.5), "#5a3a22")
    LANDMARK["glow"].append(face)
    LANDMARK["loc"] = (0, 27.5, 9)
    for x in (-6, 6):
        for y in (4, 14):
            box("tree_t", (0.5, 0.5, 2.6), (x, y, 1.3), "#6b4a2a")
            box("tree_l", (2.4, 2.4, 2.2), (x, y, 3.4), "#5fae5a", grunge=0.4)
    sun((0.8, 0.15, 0.6), 2.4).data.color = hexcol("#fff3dc")[:3]
    CROWD_ZONE = (-8, 8, 2.0, 18.0)


SETS.update({"town": set_town, "grand_hall": set_grand_hall, "corridor": set_corridor, "forest": set_forest, "shore": set_shore,
             "school_hall": set_school_hall, "backrooms": set_backrooms})
SETS.get(SB.get("set"), set_office)()


# ---------------------------------------------------------------- characters
class Char:
    def __init__(self, spec, pos, facing=0.0, extra=False):
        self.id = spec["id"]
        self.root = empty(f"{self.id}_root", (pos[0], pos[1], 0))
        self.root.rotation_euler = (0, 0, facing)
        self.pos = [pos[0], pos[1]]
        self.facing = facing
        skin = spec.get("skin", "skin_yellow")
        shirt = spec.get("shirt", "blue")
        pants = spec.get("pants", "navy")
        r = self.root
        self.hipL = empty("hipL", (-0.25, 0, 0.95), r)
        self.hipR = empty("hipR", (0.25, 0, 0.95), r)
        box("legL", (0.46, 0.46, 0.95), (0, 0, -0.475), pants, self.hipL)
        box("legR", (0.46, 0.46, 0.95), (0, 0, -0.475), pants, self.hipR)
        self.torso = empty("torso", (0, 0, 0.95), r)
        box("body", (1.0, 0.5, 1.0), (0, 0, 0.5), shirt, self.torso)
        if spec.get("tie"):
            box("tie", (0.14, 0.02, 0.6), (0, -0.26, 0.62), "red", self.torso)
        self.shL = empty("shL", (-0.72, 0, 0.95), self.torso)
        self.shR = empty("shR", (0.72, 0, 0.95), self.torso)
        sleeve = spec.get("sleeve", shirt)
        box("armL", (0.42, 0.42, 0.95), (0, 0, -0.45), sleeve, self.shL)
        box("armR", (0.42, 0.42, 0.95), (0, 0, -0.45), sleeve, self.shR)
        box("handL", (0.4, 0.4, 0.2), (0, 0, -0.85), skin, self.shL)
        box("handR", (0.4, 0.4, 0.2), (0, 0, -0.85), skin, self.shR)
        self.neck = empty("neck", (0, 0, 1.0), self.torso)
        box("head", (0.82, 0.78, 0.8), (0, 0, 0.42), skin, self.neck)
        box("eyeL", (0.1, 0.02, 0.15), (-0.17, -0.4, 0.48), "black", self.neck, rough=0.2)
        box("eyeR", (0.1, 0.02, 0.15), (0.17, -0.4, 0.48), "black", self.neck, rough=0.2)
        self.browL = box("browL", (0.18, 0.02, 0.04), (-0.17, -0.405, 0.64), "black", self.neck)
        self.browR = box("browR", (0.18, 0.02, 0.04), (0.17, -0.405, 0.64), "black", self.neck)
        self.mouth = box("mouth", (0.26, 0.02, 0.05), (0, -0.405, 0.26), "#3a1010", self.neck)
        if spec.get("glasses"):
            box("glass", (0.62, 0.03, 0.2), (0, -0.42, 0.49), "black", self.neck, rough=0.1)
        hat = spec.get("hat", "none")
        hair = spec.get("hair", "black")
        if hat == "hardhat":
            cyl("hat", 0.5, 0.3, (0, 0, 0.92), "yellow", self.neck)
            cyl("brim", 0.6, 0.05, (0, -0.05, 0.8), "yellow", self.neck)
        elif hat == "cap":
            box("cap", (0.86, 0.82, 0.18), (0, 0, 0.88), shirt, self.neck)
            box("visor", (0.6, 0.4, 0.05), (0, -0.55, 0.82), shirt, self.neck)
        elif hat == "crown":
            cyl("crown", 0.36, 0.3, (0, 0, 0.97), "gold", self.neck, verts=8)
        elif hat == "tophat":
            cyl("toph", 0.33, 0.7, (0, 0, 1.17), "black", self.neck)
            cyl("topb", 0.55, 0.05, (0, 0, 0.84), "black", self.neck)
        elif hair != "none":
            box("hair", (0.88, 0.86, 0.16), (0, 0.0, 0.88), hair, self.neck)
            box("hairback", (0.86, 0.12, 0.5), (0, 0.38, 0.62), hair, self.neck)
        self.extra = extra
        for o in (r, self.hipL, self.hipR, self.torso, self.shL, self.shR, self.neck, self.mouth, self.browL, self.browR):
            o.rotation_mode = "XYZ"
        self.key_rest(1)

    # -- keyframe helpers
    def k(self, obj, path, frame, value):
        if path == "rx":
            obj.rotation_euler[0] = value; obj.keyframe_insert("rotation_euler", index=0, frame=frame)
        elif path == "ry":
            obj.rotation_euler[1] = value; obj.keyframe_insert("rotation_euler", index=1, frame=frame)
        elif path == "rz":
            obj.rotation_euler[2] = value; obj.keyframe_insert("rotation_euler", index=2, frame=frame)
        elif path == "loc":
            obj.location = value; obj.keyframe_insert("location", frame=frame)
        elif path == "z":
            obj.location[2] = value; obj.keyframe_insert("location", index=2, frame=frame)
        elif path == "sz":
            obj.scale[2] = value; obj.keyframe_insert("scale", index=2, frame=frame)

    def key_rest(self, f, keep_root=True):
        for o in (self.hipL, self.hipR, self.shL, self.shR, self.neck, self.torso):
            for p in ("rx", "ry", "rz"):
                self.k(o, p, f, 0.0)
        self.k(self.mouth, "sz", f, 0.05)
        self.k(self.browL, "ry", f, 0.0)
        self.k(self.browR, "ry", f, 0.0)
        self.k(self.browL, "z", f, 0.64)
        self.k(self.browR, "z", f, 0.64)
        self.k(self.root, "loc", f, (self.pos[0], self.pos[1], 0))
        self.k(self.root, "rz", f, self.facing)
        self.k(self.root, "rx", f, 0.0)


def osc(f0, f1, period):
    """yield (frame, phase_sign) alternating every half period"""
    step = max(int(period * FPS / 2), 1)
    s = 1
    f = f0
    while f < f1:
        yield f, s
        s = -s
        f += step


def act(c: Char, action, f0, f1, target=None, others=None):
    f1 = max(f1, f0 + 2)
    dur = f1 - f0
    c.key_rest(f0)
    if action in ("idle", "listen", "type"):
        for f, s in osc(f0, f1, 1.6):
            c.k(c.torso, "rx", f, 0.03 * s)
            c.k(c.neck, "rz", f, 0.08 * s)
        if action == "type":
            for f, s in osc(f0, f1, 0.25):
                c.k(c.shL, "rx", f, -1.3 + 0.12 * s)
                c.k(c.shR, "rx", f, -1.3 - 0.12 * s)
    elif action == "talk":
        for f, s in osc(f0, f1, 0.22):
            c.k(c.mouth, "sz", f, 0.13 if s > 0 else 0.04)
        for f, s in osc(f0, f1, 0.9):
            c.k(c.neck, "rx", f, 0.07 * s)
            c.k(c.shR, "rx", f, -0.6 if s > 0 else -0.2)
            c.k(c.shR, "ry", f, -0.2 * s)
    elif action in ("walk", "run", "walk_to", "run_to"):
        fast = action.startswith("run")
        tx, ty = target if target else (c.pos[0] + (3 if c.pos[0] < 0 else -3), c.pos[1])
        ang = math.atan2(tx - c.pos[0], -(ty - c.pos[1])) if (tx, ty) != tuple(c.pos) else c.facing
        c.k(c.root, "rz", f0, ang)
        amp = 0.9 if fast else 0.6
        for f, s in osc(f0, f1, 0.35 if fast else 0.55):
            c.k(c.hipL, "rx", f, amp * s)
            c.k(c.hipR, "rx", f, -amp * s)
            c.k(c.shL, "rx", f, -amp * s)
            c.k(c.shR, "rx", f, amp * s)
            c.k(c.root, "z", f, 0.06 if s > 0 else 0.0)
        c.k(c.root, "loc", f1 - 1, (tx, ty, 0))
        c.pos = [tx, ty]
        c.k(c.root, "rz", f1 - 1, ang)
        c.facing = ang if CINEMA else 0.0
    elif action == "jump":
        for i in range(max(1, dur // 14)):
            a = f0 + i * 14
            c.k(c.root, "z", a, 0.0)
            c.k(c.shL, "rx", a, 0.0); c.k(c.shR, "rx", a, 0.0)
            c.k(c.root, "z", a + 7, 1.4)
            c.k(c.shL, "rx", a + 7, -2.8); c.k(c.shR, "rx", a + 7, -2.8)
            c.k(c.mouth, "sz", a + 7, 0.14)
            c.k(c.root, "z", a + 14, 0.0)
    elif action in ("shocked", "scared"):
        c.k(c.root, "z", f0 + 3, 0.5)
        c.k(c.root, "z", f0 + 7, 0.0)
        c.k(c.shL, "ry", f0 + 4, 2.2); c.k(c.shR, "ry", f0 + 4, -2.2)
        c.k(c.mouth, "sz", f0 + 3, 0.18)
        c.k(c.browL, "z", f0 + 3, 0.72); c.k(c.browR, "z", f0 + 3, 0.72)
        for f, s in osc(f0 + 8, f1, 0.12):
            c.k(c.torso, "rz", f, 0.05 * s)
    elif action in ("cheer", "celebrate", "laugh"):
        for f, s in osc(f0, f1, 0.4):
            c.k(c.shL, "rx", f, -2.9 if s > 0 else -2.2)
            c.k(c.shR, "rx", f, -2.2 if s > 0 else -2.9)
            c.k(c.root, "z", f, 0.35 if s > 0 else 0.0)
            c.k(c.mouth, "sz", f, 0.16)
            if action == "laugh":
                c.k(c.torso, "rx", f, 0.25 if s > 0 else 0.05)
    elif action == "dance":
        for f, s in osc(f0, f1, 0.45):
            c.k(c.torso, "ry", f, 0.25 * s)
            c.k(c.shL, "rx", f, -2.8 if s > 0 else -0.4)
            c.k(c.shR, "rx", f, -0.4 if s > 0 else -2.8)
            c.k(c.hipL, "ry", f, 0.3 * s)
            c.k(c.hipR, "ry", f, 0.3 * s)
            c.k(c.root, "rz", f, c.facing + 0.4 * s)
            c.k(c.root, "z", f, 0.15 if s > 0 else 0.0)
    elif action == "sneeze":
        mid = f0 + int(dur * 0.45)
        c.k(c.neck, "rx", mid - 1, 0.55)
        c.k(c.torso, "rx", mid - 1, 0.25)
        c.k(c.mouth, "sz", mid - 1, 0.17)
        c.k(c.neck, "rx", mid + 2, -0.6)
        c.k(c.torso, "rx", mid + 2, -0.3)
        c.k(c.mouth, "sz", mid + 2, 0.04)
        bpy.ops.mesh.primitive_ico_sphere_add(radius=0.5, subdivisions=2)
        p = bpy.context.object
        p.data.materials.append(mat("#f6fbff", 0.9, 0.6))
        p.location = (c.pos[0], c.pos[1] - 1.4, 2.25)
        for fr, s in ((mid, 0.01), (mid + 2, 0.7), (mid + 7, 1.1), (mid + 11, 0.01)):
            p.scale = (s, s, s)
            p.keyframe_insert("scale", frame=fr)
        p.scale = (0.01, 0.01, 0.01)
        p.keyframe_insert("scale", frame=f0)
        for o in others or []:
            if o is not c and abs(o.pos[0] - c.pos[0]) < 6:
                knock(o, mid + 3, f1)
    elif action in ("fall", "faint"):
        c.k(c.root, "rx", f0 + 2, 0.0)
        c.k(c.root, "rx", f0 + 10, PI / 2)
        c.k(c.root, "z", f0 + 10, 0.25)
        c.k(c.root, "rx", f1 - 1, PI / 2)
    elif action in ("angry", "shout"):
        c.k(c.browL, "ry", f0 + 2, -0.45); c.k(c.browR, "ry", f0 + 2, 0.45)
        for f, s in osc(f0, f1, 0.1):
            c.k(c.root, "loc", f, (c.pos[0] + 0.04 * s, c.pos[1], 0))
            c.k(c.mouth, "sz", f, 0.15 if s > 0 else 0.09)
        c.k(c.shL, "ry", f0 + 3, 0.5); c.k(c.shR, "ry", f0 + 3, -0.5)
        c.k(c.root, "loc", f1 - 1, (c.pos[0], c.pos[1], 0))
    elif action in ("facepalm", "sad", "cry"):
        c.k(c.neck, "rx", f0 + 5, 0.35)
        c.k(c.shR, "rx", f0 + 6, -2.4)
        c.k(c.shR, "ry", f0 + 6, 0.5)
        if action == "cry":
            for f, s in osc(f0 + 6, f1, 0.15):
                c.k(c.torso, "rz", f, 0.04 * s)
    elif action == "point":
        c.k(c.shR, "rx", f0 + 4, -1.55)
        c.k(c.mouth, "sz", f0 + 4, 0.12)
    elif action == "spin":
        c.k(c.root, "rz", f0, c.facing)
        c.k(c.root, "rz", f1 - 1, c.facing + 2 * PI * max(1, dur // 20))
    elif action in ("fly", "launch"):
        c.k(c.root, "z", f0 + 2, 0.0)
        c.k(c.root, "z", f1 - 1, 12.0)
        c.k(c.shL, "rx", f0 + 4, -3.0); c.k(c.shR, "rx", f0 + 4, -3.0)
    elif action == "sit":
        c.k(c.hipL, "rx", f0 + 6, -PI / 2); c.k(c.hipR, "rx", f0 + 6, -PI / 2)
        c.k(c.root, "z", f0 + 6, -0.45)
        c.k(c.hipL, "rx", f1 - 1, -PI / 2); c.k(c.hipR, "rx", f1 - 1, -PI / 2)
        c.k(c.root, "z", f1 - 1, -0.45)
    elif action == "bow":
        c.k(c.torso, "rx", f0 + 8, 0.7)
        c.k(c.torso, "rx", f1 - 1, 0.7)
    elif action == "walk_forward":
        ly = LANDMARK["loc"][1]
        act(c, "walk_to", f0, f1, (c.pos[0], min(c.pos[1] + max(2.0, dur / FPS * 1.1), ly - 5)))
        return
    elif action == "run_away":
        act(c, "run_to", f0, f1, (c.pos[0] + rng.uniform(-1, 1), c.pos[1] - 6))
        return
    elif action == "look_around":
        for f, s in osc(f0, f1, 1.5):
            c.k(c.neck, "rz", f, 0.55 * s)
            c.k(c.torso, "rz", f, 0.12 * s)
    elif action in ("turn_back", "turn_around"):
        c.k(c.root, "rz", f0 + 2, c.facing)
        c.facing = 0.0 if abs(math.cos(c.facing)) < 0.5 or math.cos(c.facing) < 0 else PI
        c.k(c.root, "rz", min(f0 + 16, f1 - 1), c.facing)
    elif action in ("crouch", "hide"):
        c.k(c.hipL, "rx", f0 + 6, -1.3); c.k(c.hipR, "rx", f0 + 6, -1.3)
        c.k(c.root, "z", f0 + 6, -0.42)
        c.k(c.torso, "rx", f0 + 6, 0.45)
        c.k(c.shL, "rx", f0 + 6, -2.6); c.k(c.shR, "rx", f0 + 6, -2.6)
        for o_, p_, v_ in ((c.hipL, "rx", -1.3), (c.hipR, "rx", -1.3), (c.root, "z", -0.42), (c.torso, "rx", 0.45),
                           (c.shL, "rx", -2.6), (c.shR, "rx", -2.6)):
            c.k(o_, p_, f1 - 1, v_)
        for f, s in osc(f0 + 8, f1, 0.14):
            c.k(c.torso, "rz", f, 0.03 * s)
    elif action in ("freeze", "stare"):
        for f, s in osc(f0, f1, 2.4):
            c.k(c.torso, "rx", f, 0.015 * s)
    elif action == "reach":
        c.k(c.shR, "rx", f1 - 1, -1.45)
        c.k(c.neck, "rx", f1 - 1, -0.1)
    elif action == "knock":
        for f, s in osc(f0 + 2, f1, 0.3):
            c.k(c.shR, "rx", f, -1.6 if s > 0 else -1.2)
    else:  # unknown -> idle
        act(c, "idle", f0, f1)
        return
    keepz = action in ("fly", "launch", "fall", "faint", "sit", "crouch", "hide")
    c.k(c.root, "loc", f1 - 1, (c.pos[0], c.pos[1], c.root.location[2] if keepz else 0))


def knock(o: Char, f, f_end):
    o.k(o.root, "rx", f - 1, 0.0)
    o.k(o.root, "loc", f - 1, (o.pos[0], o.pos[1], 0))
    o.pos = [o.pos[0] + (1.5 if o.pos[0] >= 0 else -1.5), o.pos[1] + 2.0]
    o.k(o.root, "loc", f + 6, (o.pos[0], o.pos[1], 0.25))
    o.k(o.root, "rx", f + 6, -PI / 2)
    o.k(o.root, "rx", f_end - 1, -PI / 2)


# ---------------------------------------------------------------- cast
chars = {}
mains = SB["characters"][:4]
n = len(mains)
for i, spec in enumerate(mains):
    x = (i - (n - 1) / 2) * (1.6 if CINEMA else 1.9)
    fac = (0.0 if spec.get("facing") == "camera" else PI) if CINEMA else 0.0
    chars[spec["id"]] = Char(spec, (x, MAIN_Y), facing=fac)
extras = []


class Walker:
    """Cheap crowd person (6 boxes): sways, turns to stare at the camera, panics, kneels, walks."""

    def __init__(self, pos):
        self.pos = list(pos)
        self.facing = PI
        self.root = empty("crowd", (pos[0], pos[1], 0))
        self.root.rotation_mode = "XYZ"
        self.root.rotation_euler = (0, 0, PI)
        skin = rng.choice(["skin_yellow", "skin_light", "skin_tan", "skin_brown"])
        shirt = rng.choice(["#e05a47", "#3b82d9", "#f2c14e", "#5fae5a", "#e6e6e6", "#a46bd6", "#f28fb1",
                            "#2fb3a6", "#f08a24"]) if BRIGHT["v"] else rng.choice(["#2b2b2b", "#3c4a5c", "#5a3d3d", "#2f4a3a", "#6b6b6b", "#c9c9c9", "#7a5a2a", "#253552",
                            "#8a2f2f", "#d6d0c2"])
        pants = rng.choice(["#1f2d4d", "#1b1b1b", "#3b3b3b", "#4a3a2a", "#5d6b7a"])
        r = self.root
        box("cl", (0.95, 0.46, 0.95), (0, 0, 0.475), pants, r)
        box("cb", (1.0, 0.5, 1.0), (0, 0, 1.45), shirt, r)
        box("ca", (0.4, 0.4, 0.95), (-0.72, 0, 1.47), shirt, r)
        box("ca", (0.4, 0.4, 0.95), (0.72, 0, 1.47), shirt, r)
        self.head = empty("ch", (0, 0, 1.95), r)
        self.head.rotation_mode = "XYZ"
        box("chd", (0.8, 0.76, 0.78), (0, 0, 0.4), skin, self.head)
        hc = rng.choice(["#1b1b1b", "#3a2a1a", "#d8c9a0", "#6b4a2a", None])
        if hc:
            box("chr", (0.86, 0.84, 0.18), (0, 0.02, 0.86), hc, self.head)
            box("chb", (0.84, 0.14, 0.5), (0, 0.37, 0.6), hc, self.head)
        box("ce", (0.5, 0.02, 0.12), (0, -0.39, 0.46), "#111111", self.head)
        self.k(1)

    def k(self, f, rz=None, z=0.0, rx=0.0, loc=None):
        if loc is not None:
            self.pos = list(loc)
        self.root.location = (self.pos[0], self.pos[1], z)
        self.root.keyframe_insert("location", frame=f)
        self.root.rotation_euler = (rx, 0, self.facing if rz is None else rz)
        self.root.keyframe_insert("rotation_euler", frame=f)

    def do(self, how, f0, f1):
        f1 = max(f1, f0 + 2)
        d = rng.randint(0, 10)
        self.k(f0)
        if how == "turn":  # everyone slowly turns to stare at the camera
            a = f0 + d * 2
            self.k(min(a, f1 - 2))
            self.facing = 0.0
            self.k(min(a + 14, f1 - 1))
        elif how == "face_away":
            self.facing = PI
            self.k(min(f0 + 12 + d, f1 - 1))
        elif how == "panic":
            for f, s_ in osc(f0 + d, f1, 0.18):
                self.k(f, rz=self.facing + 0.35 * s_)
        elif how == "kneel":
            self.k(min(f0 + 8 + d, f1 - 1), z=-0.55, rx=0.25)
            self.k(f1 - 1, z=-0.55, rx=0.25)
        elif how == "walk":
            tx, ty = self.pos[0], self.pos[1] + (f1 - f0) / FPS * 0.9
            for f, s_ in osc(f0, f1, 0.55):
                fr = (f - f0) / max(f1 - f0, 1)
                self.root.location = (self.pos[0], self.pos[1] + (ty - self.pos[1]) * fr, 0.05 if s_ > 0 else 0)
                self.root.keyframe_insert("location", frame=f)
            self.k(f1 - 1, loc=(tx, ty))
        else:  # still / murmur: tiny sway, heads turning a little
            amp = 0.02 if how == "still" else 0.2
            for f, s_ in osc(f0 + d, f1, 1.8 + d * 0.1):
                self.head.rotation_euler = (0, 0, amp * s_ * rng.uniform(0.5, 1.0))
                self.head.keyframe_insert("rotation_euler", frame=f)


crowd_people = []
if CINEMA and CROWD_ZONE:
    x0, x1, y0, y1 = CROWD_ZONE
    want = max(0, min(int(SB.get("extras", 40)), 110))
    tries = 0
    taken = []
    while len(crowd_people) < want and tries < want * 30:
        tries += 1
        x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
        if abs(x) < 2.6:  # keep an aisle for the main characters to walk down
            continue
        if any((x - a) ** 2 + (y - b) ** 2 < 1.3 for a, b in taken):
            continue
        taken.append((x, y))
        crowd_people.append(Walker((x, y)))

# the "figure": a tall shadow with glowing eyes, hidden until an event shows it
figure = None
if CINEMA:
    figure = Char({"id": "figure", "shirt": "#050505", "pants": "#050505", "skin": "#0a0a0a", "hair": "none"},
                  (0, -200), facing=0.0)
    for nm in ("eyeL", "eyeR"):
        for o in bpy.data.objects:
            if o.name.startswith(nm) and o.parent == figure.neck:
                o.material_slots[0].material = mat("#ffffff", 0.2, 12.0)
    figure.mouth.scale[2] = 0.0
    figure.root.scale = (1.35, 1.35, 1.35)

spots = EXTRA_SPOTS[:]
rng.shuffle(spots)
shirts = ["red", "blue", "green", "orange", "purple", "teal", "white", "grey", "pink", "yellow", "black"]
skins = ["skin_yellow", "skin_light", "skin_tan", "skin_brown"]
hats = ["none", "none", "none", "cap", "hardhat", "none"]
for j in range(0 if CINEMA else min(int(SB.get("extras", 4)), len(spots), 8)):
    x, y, fac = spots[j]
    spec = {"id": f"extra{j}", "shirt": rng.choice(shirts), "pants": rng.choice(["navy", "black", "brown", "grey"]),
            "skin": rng.choice(skins), "hat": rng.choice(hats), "hair": rng.choice(["black", "brown", "none"]),
            "tie": rng.random() < 0.3}
    extras.append(Char(spec, (x, y), facing=fac, extra=True))
everyone = list(chars.values()) + extras

# ---------------------------------------------------------------- shots, actions, cameras
cam_data = bpy.data.cameras.new("cam")
cam = bpy.data.objects.new("cam", cam_data)
sc.collection.objects.link(cam)
sc.camera = cam
cam_data.lens = 26
cam_data.sensor_fit = "VERTICAL"
cam_data.sensor_height = 36
aim = empty("aim", (0, 0, 2))
tc = cam.constraints.new("TRACK_TO")
tc.target = aim
tc.track_axis = "TRACK_NEGATIVE_Z"
tc.up_axis = "UP_Y"

FRAMING = {  # (distance, height, aim_z, side offset)
    "wide": (7.5, 3.3, 1.5, 0.0),
    "medium": (5.2, 2.6, 2.0, 0.7),
    "closeup": (2.9, 2.5, 2.25, 0.35),
    "low_angle": (3.6, 0.5, 2.0, 0.9),
    "top": (4.5, 8.5, 0.8, 0.0),
    "two_shot": (6.5, 2.8, 1.9, 0.0),
}



def fwd_of(a):
    return math.sin(a), -math.cos(a)


for g in LANDMARK["glow"]:  # own material so its glow can be animated alone
    g.material_slots[0].material = g.material_slots[0].material.copy()
if figure:
    figure.root.scale = (0, 0, 0)
    figure.root.keyframe_insert("scale", frame=1)
BEHIND_LIGHT = None
if CINEMA and LANDMARK["doors"]:
    lx_, ly_, lz_ = LANDMARK["loc"]
    BEHIND_LIGHT = light("AREA", (lx_, ly_ + 1.2, lz_), 0.0, "#fff1d0", 9, rot=(-PI / 2, 0, 0), flicker=False)
    _set(BEHIND_LIGHT.data, "use_shadow", False)
    BEHIND_LIGHT.data.keyframe_insert("energy", frame=1)
STATE = {"dark": False}


def key_energy(o, f, e):
    o.data.energy = e
    o.data.keyframe_insert("energy", frame=f)


def key_emit(obj, f, v):
    b = obj.material_slots[0].material.node_tree.nodes["Principled BSDF"]
    b.inputs["Emission Color" if "Emission Color" in b.inputs else "Emission"].default_value = \
        b.inputs["Base Color"].default_value
    b.inputs["Emission Strength"].default_value = v
    b.inputs["Emission Strength"].keyframe_insert("default_value", frame=f)


def show_figure(f, pos, facing=0.0):
    figure.k(figure.root, "loc", f - 1, (figure.pos[0], figure.pos[1], 0))
    figure.root.scale = figure.root.scale
    figure.root.keyframe_insert("scale", frame=f - 1)
    figure.pos = list(pos)
    figure.facing = facing
    figure.k(figure.root, "loc", f, (pos[0], pos[1], 0))
    figure.k(figure.root, "rz", f, facing)
    figure.root.scale = (1.35, 1.35, 1.35)
    figure.root.keyframe_insert("scale", frame=f)


def event(ev, f0, f1, foc):
    lx, ly, lz = LANDMARK["loc"]
    if ev == "doors_open" and LANDMARK["doors"]:
        for parts, sgn in LANDMARK["doors"]:
            for d, x in parts:
                d.keyframe_insert("location", frame=f0)
                d.location[0] = x + sgn * 4.6
                d.keyframe_insert("location", frame=max(f1 - 1, f0 + 30))
        lk = LANDMARK.get("leak")
        if lk:
            lk.keyframe_insert("scale", frame=f0 + 4)
            lk.scale = (0, 0, 0)
            lk.keyframe_insert("scale", frame=f0 + 12)
        if BEHIND_LIGHT:
            key_energy(BEHIND_LIGHT, f0, BEHIND_LIGHT.data.energy)
            key_energy(BEHIND_LIGHT, max(f1 - 1, f0 + 30), 1800)
        for g in LANDMARK["glow"]:
            key_emit(g, f0, 0.0)
            key_emit(g, max(f1 - 1, f0 + 30), 8.0)
    elif ev == "glow":
        for g in LANDMARK["glow"]:
            key_emit(g, f0, 0.0)
            key_emit(g, f0 + 10, 12.0)
    elif ev == "glow_off":
        for g in LANDMARK["glow"]:
            key_emit(g, f0, 12.0)
            key_emit(g, f0 + 3, 0.0)
    elif ev == "lights_flicker":
        for o, base in LIGHTS:
            cur = base * (0.03 if STATE["dark"] else 1.0)
            key_energy(o, f0, cur)
            f = f0 + 1
            while f < min(f0 + 34, f1 - 2):
                key_energy(o, f, cur * rng.choice((0.02, 0.1, 1.0, 1.2)))
                f += rng.randint(1, 4)
            key_energy(o, min(f0 + 36, f1 - 1), cur)
    elif ev in ("lights_out", "lights_on"):
        dark = ev == "lights_out"
        for o, base in LIGHTS:
            key_energy(o, f0, base * (1.0 if dark else 0.03))
            key_energy(o, f0 + 3, base * (0.03 if dark else 1.0))
        for o in EMERG:
            key_energy(o, f0, 0.0 if dark else 500)
            key_energy(o, f0 + 4, 500 if dark else 0.0)
        STATE["dark"] = dark
    elif ev == "figure" and figure:
        show_figure(f0, (lx + rng.choice((-1.5, 1.5)), ly - 5), 0.0)
    elif ev == "figure_close" and figure and foc:
        fx, fy = fwd_of(foc.facing)
        show_figure(f0, (foc.pos[0] - fx * 2.2 + 1.1, foc.pos[1] - fy * 2.2), foc.facing)
    elif ev == "figure_gone" and figure:
        figure.root.keyframe_insert("scale", frame=f0 - 1)
        figure.root.scale = (0, 0, 0)
        figure.root.keyframe_insert("scale", frame=f0)
    elif ev == "crowd_vanish":
        for w in crowd_people:
            w.root.scale = (1, 1, 1)
            w.root.keyframe_insert("scale", frame=f0 - 1)
            w.root.scale = (0, 0, 0)
            w.root.keyframe_insert("scale", frame=f0)
        crowd_people.clear()


def cine_camera(kind, foc, pre, f0, f1):
    lx, ly, lz = LANDMARK["loc"]
    if foc is not None:
        (px, py), pfac = pre[foc.id]
        ex, ey = foc.pos
    else:
        px = py = ex = ey = 0.0
        pfac = PI
    sd = rng.choice((-1, 1))
    fx, fy = fwd_of(pfac)
    lens = 26
    if kind == "establishing":
        cs, ce = (px + 3 * sd, py - 15, 9.5), (px + 2 * sd, py - 11.5, 8.0)
        a_s = a_e = (lx * 0.5, (py + ly) / 2, max(lz * 0.55, 2.0))
        lens = 22
    elif kind in ("behind", "follow"):
        fx2, fy2 = fwd_of(foc.facing) if foc else (fx, fy)
        cs = (px - fx * 3.4 + 0.9 * sd, py - fy * 3.4, 2.9)
        ce = (ex - fx2 * 2.8 + 0.7 * sd, ey - fy2 * 2.8, 2.7)
        a_s = (px + fx * 8, py + fy * 8, 2.4)
        a_e = (ex + fx2 * 8, ey + fy2 * 8, 2.4)
        lens = 28
    elif kind in ("face", "closeup", "slow_push"):
        dd = 2.0 if kind == "closeup" else 3.0
        cs = (ex + fx * dd + 0.35 * sd, ey + fy * dd, 2.45)
        ce = (ex + fx * (dd * 0.72) + 0.25 * sd, ey + fy * (dd * 0.72), 2.4)
        a_s = a_e = (ex, ey, 2.3)
        lens = 40 if kind == "closeup" else 34
    elif kind == "landmark":
        back = 12 if CROWD_ZONE else 9
        cs, ce = (lx + 0.8 * sd, ly - back, 0.9), (lx + 0.5 * sd, ly - back + 1.6, 1.2)
        a_s, a_e = (lx, ly, max(lz * 0.35, 1.0)), (lx, ly, max(lz * 0.8, 1.6))
        lens = 22
    elif kind == "crowd" and CROWD_ZONE:
        x0, x1, y0, y1 = CROWD_ZONE
        cs, ce = (-5 * sd, y0 - 5, 3.4), (5 * sd, y0 - 4.5, 3.4)
        a_s = a_e = (0, (y0 + y1) / 2, 1.6)
        lens = 24
    elif kind == "top":
        cs, ce = (px, py - 0.6, 12), (px, py - 0.5, 9.5)
        a_s = a_e = (px, py + 0.5, 0)
        lens = 30
    elif kind == "pov":
        cs = (px + fx * 0.7, py + fy * 0.7, 2.45)
        ce = (px + fx * 1.7, py + fy * 1.7, 2.45)
        a_s = a_e = (lx, ly, max(lz * 0.5, 1.6))
        lens = 26
    else:  # "wide"
        cs, ce = (px + 2 * sd, py - 8, 3.6), (px + 1.6 * sd, py - 7, 3.3)
        a_s = a_e = (px, py + 4, 1.8)
        lens = 24
    def clampc(p_):
        xm = CAM_BOUNDS.get("xmax", 1e9)
        return (max(-xm, min(xm, p_[0])), max(CAM_BOUNDS["ymin"], p_[1]), min(CAM_BOUNDS["zmax"], p_[2]))
    cs, ce = clampc(cs), clampc(ce)
    fe = max(f1 - 1, f0 + 1)
    cam.location = cs; cam.keyframe_insert("location", frame=f0)
    cam.location = ce; cam.keyframe_insert("location", frame=fe)
    aim.location = a_s; aim.keyframe_insert("location", frame=f0)
    aim.location = a_e; aim.keyframe_insert("location", frame=fe)
    cam_data.lens = lens
    cam_data.keyframe_insert("lens", frame=f0)
    cam_data.keyframe_insert("lens", frame=fe)
    return cs


total_frames = 1
for shot in SB["shots"]:
    f0 = int(round(shot["start"] * FPS)) + 1
    f1 = int(round(shot["end"] * FPS)) + 1
    total_frames = max(total_frames, f1)
    acted = set()
    pre = {c.id: (tuple(c.pos), c.facing) for c in chars.values()}
    for a in shot.get("actions", []):
        c = chars.get(a.get("char"))
        if not c:
            continue
        tgt = None
        if a.get("target") in chars and a["target"] != c.id:
            t = chars[a["target"]]
            tgt = (t.pos[0] + (1.2 if c.pos[0] > t.pos[0] else -1.2), t.pos[1])
        act(c, a.get("action", "idle"), f0, f1, tgt, everyone)
        acted.add(c.id)
    talker = shot.get("talking")
    if talker in chars and talker not in acted:
        act(chars[talker], "talk", f0, f1)
        acted.add(talker)
    for c in chars.values():
        if c.id not in acted:
            act(c, "idle", f0, f1)
    crowd = shot.get("crowd", "idle")
    for e in extras:
        if e.root.rotation_euler[0] != 0:  # knocked over
            continue
        act(e, crowd if crowd in ("cheer", "shocked", "laugh", "dance", "idle", "type") else "idle",
            f0 + rng.randint(0, 3), f1, None, None)

    for w in crowd_people:
        w.do(crowd if crowd in ("still", "murmur", "turn", "face_away", "panic", "kneel", "walk") else "still", f0, f1)
    foc_c = chars.get(shot.get("focus")) or (list(chars.values())[0] if chars else None)
    for ev in shot.get("events", []) or []:
        event(ev, f0, f1, foc_c)
    if CINEMA:
        cs = cine_camera(shot.get("camera", "wide"), foc_c, pre, f0, f1)
        if shot.get("shake"):
            for i, f in enumerate(range(f0 + 1, min(f0 + 14, f1 - 1), 2)):
                j = 0.07 * (1 - i / 7)
                cam.location = (cs[0] + rng.uniform(-j, j), cs[1], cs[2] + rng.uniform(-j, j))
                cam.keyframe_insert("location", frame=f)
        continue

    # camera
    kind = shot.get("camera", "medium")
    dist, h, az, side = FRAMING.get(kind, FRAMING["medium"])
    foc = chars.get(shot.get("focus")) or (list(chars.values())[0] if chars else None)
    if kind in ("wide", "two_shot") or foc is None:
        cx = sum(c.pos[0] for c in chars.values()) / max(len(chars), 1)
        cy = sum(c.pos[1] for c in chars.values()) / max(len(chars), 1)
    else:
        cx, cy = foc.pos
    sgn = rng.choice((-1, 1))
    start = (cx + side * sgn, cy - dist, h)
    end = (cx + side * sgn * 0.8, cy - dist * 0.88, h - (0.05 if kind != "top" else 0))
    cam.location = start; cam.keyframe_insert("location", frame=f0)
    cam.location = end; cam.keyframe_insert("location", frame=max(f1 - 1, f0 + 1))
    aim.location = (cx, cy, az); aim.keyframe_insert("location", frame=f0)
    aim.location = (cx, cy, az); aim.keyframe_insert("location", frame=max(f1 - 1, f0 + 1))
    if shot.get("shake"):
        for i, f in enumerate(range(f0 + 1, min(f0 + 14, f1 - 1), 2)):
            j = 0.09 * (1 - i / 7)
            cam.location = (start[0] + rng.uniform(-j, j), start[1], start[2] + rng.uniform(-j, j))
            cam.keyframe_insert("location", frame=f)

# linear interpolation everywhere (snappy, no ease drift between shots)
for ob in bpy.data.objects:
    if CINEMA and ob in (cam, aim):
        continue
    if ob.animation_data and ob.animation_data.action:
        for fc in ob.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
if CINEMA:
    # smooth eased camera moves, hard cuts between shots, and a little handheld drift
    for ob in (cam, aim):
        for fc in ob.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "BEZIER"
                kp.handle_left_type = kp.handle_right_type = "AUTO_CLAMPED"
            if ob is aim:
                m = fc.modifiers.new("NOISE")
                m.scale = 40
                m.strength = 0.06
    for fc in cam_data.animation_data.action.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "CONSTANT"

sc.frame_start = 1
sc.frame_end = total_frames
print(f"ENGINE: {len(everyone)} characters, {len(SB['shots'])} shots, {total_frames} frames", flush=True)
if "--preview" in ARGS:
    for fr in [int(x) for x in ARGS[ARGS.index("--preview") + 1].split(",")]:
        sc.frame_set(fr)
        sc.render.filepath = f"{OUT}preview_{fr:04d}.png"
        bpy.ops.render.render(write_still=True)
else:
    bpy.ops.render.render(animation=True)
