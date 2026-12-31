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

TRUE_COLOR = ("palace", "old_town", "outback", "ward", "woods", "coast")


def hexcol(c):
    c = COLORS.get(c, c)
    if not isinstance(c, str) or not c.startswith("#") or len(c) != 7:
        c = "#8a8f98"
    v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    if SB.get("set") in TRUE_COLOR:  # Blender wants linear light; the older sets were tuned without this step
        v = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
    return tuple(v) + (1,)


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


_set(sc.eevee, "taa_render_samples", SB.get("taa", 5))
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
    _set(sc.eevee, "volumetric_samples", 16)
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


def bright_sky(sky_color, ambient=0.35):
    """The camera sees a bright sky; the scene is lit more softly."""
    BRIGHT["v"] = True
    world(sky_color, ambient)
    nt = sc.world.node_tree
    lp = nt.nodes.new("ShaderNodeLightPath")
    sky = nt.nodes.new("ShaderNodeBackground")
    sky.inputs[0].default_value = hexcol(sky_color)
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    nt.links.new(nt.nodes["Background"].outputs[0], mix.inputs[1])
    nt.links.new(sky.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], nt.nodes["World Output"].inputs["Surface"])
    fill = sun((-0.95, 0.15, 0.2), 1.5)  # faces look towards +y, away from the main sun
    fill.data.color = hexcol("#fff0dc")[:3]
    _set(fill.data, "use_shadow", False)


# ---- places for the history stories
def set_palace():
    global CROWD_ZONE
    BRIGHT["v"] = True
    CAM_BOUNDS.update(ymin=-11.0, zmax=9.0, xmax=8.0)
    world("#d9c4a8", 0.45)
    for x in range(-10, 11, 2):
        for y in range(-12, 28, 2):
            box("tile", (2, 2, 0.1), (x, y, -0.05), "#e9dcc3" if (x + y) // 2 % 2 else "#8c5a3c", rough=0.25)
    box("carpet", (3.0, 38, 0.04), (0, 8, 0.02), "#a3182b", rough=0.95)
    for x in (-9, 9):
        box("wall", (0.4, 42, 12), (x, 8, 6), "#f0e2c4")
        for y in range(-9, 26, 7):
            box("pilaster", (0.6, 1.1, 12), (x * 0.97, y, 6), "#fbf5e6")
            box("window", (0.5, 2.6, 6), (x * 0.985, y + 3.5, 5), "#cfe8ff", emit=1.0)
            box("curtain", (0.55, 0.6, 6.6), (x * 0.97, y + 2.1, 5.1), "#a3182b")
            box("curtain", (0.55, 0.6, 6.6), (x * 0.97, y + 4.9, 5.1), "#a3182b")
    box("backwall", (18, 0.4, 12), (0, 27, 6), "#f0e2c4")
    box("ceiling", (18, 42, 0.4), (0, 8, 12), "#fbf5e6")
    box("dais", (6, 3.5, 0.6), (0, 24.6, 0.3), "#a3182b")
    box("seat", (1.8, 1.4, 0.3), (0, 25, 1.7), "#a3182b")
    LANDMARK["glow"].append(box("throne", (2.0, 0.3, 4.2), (0, 25.8, 2.7), "gold", rough=0.25))
    for x in (-0.95, 0.95):
        box("arm", (0.25, 1.4, 1.6), (x, 25, 1.4), "gold", rough=0.25)
    for y in (0, 9, 18):
        cyl("chandelier", 1.3, 0.2, (0, y, 8.6), "gold")
        box("chain", (0.08, 0.08, 3.2), (0, y, 10.3), "gold")
        for i in range(8):
            box("candle", (0.14, 0.14, 0.5), (1.2 * math.cos(i * PI / 4), y + 1.2 * math.sin(i * PI / 4), 8.95),
                "#fff0c0", emit=5)
        light("POINT", (0, y, 7.6), 1300, "#ffe2ae", 1.0)
        light("AREA", (0, y, 11.5), 700, "#fff4e0", 8)
    LANDMARK["loc"] = (0, 25, 2.6)
    CROWD_ZONE = (-7.5, 7.5, 3.0, 20.0)


def set_old_town():
    global CROWD_ZONE
    bright_sky("#9ccbf0")
    box("ground", (80, 120, 0.2), (0, 20, -0.1), "#8f8a80", rough=1.0, grunge=0.8)
    for _ in range(260):
        box("cobble", (rng.uniform(0.5, 0.9), rng.uniform(0.4, 0.7), 0.05), (rng.uniform(-6, 6), rng.uniform(-10, 34), 0.01),
            rng.choice(["#a39d92", "#7d786f", "#b3ada1"]), rough=1.0)
    cols = ["#f3dcae", "#e9b98f", "#c9d8c0", "#f0c6b8", "#d8cbe2", "#f5ead0"]
    for i, y in enumerate(range(-8, 34, 6)):
        for sgn in (-1, 1):
            h, c = rng.uniform(7, 11), cols[(i * 2 + sgn) % 6]
            x = sgn * 9.5
            box("house", (5, 5.7, h), (x, y, h / 2), c, grunge=0.3)
            box("roof", (5.6, 4.2, 4.2), (x, y, h), "#a8492f", rot=(PI / 4, 0, 0), grunge=0.4)
            fx = x - sgn * 2.55
            for bz in (2.9, 5.6):
                box("beam", (0.1, 5.7, 0.25), (fx, y, bz), "#5a3a22")
            box("door", (0.12, 1.2, 2.3), (fx, y, 1.15), "#5a3a22")
            for wy in (-1.8, 1.8):
                for wz in (1.7, 4.3, 6.8):
                    if wz + 0.8 < h:
                        box("win", (0.12, 1.0, 1.3), (fx, y + wy, wz), "#ffe6a8", emit=0.5)
    box("church", (6, 6, 15), (0, 42, 7.5), "#e8dcc4", grunge=0.5)
    box("spire", (4.4, 4.4, 4.4), (0, 42, 15), "#4f8f7a", rot=(0.6, 0.6, PI / 4))
    LANDMARK["glow"].append(box("spire2", (1.2, 1.2, 9), (0, 42, 20), "#4f8f7a"))
    LANDMARK["loc"] = (0, 39, 9)
    sun((0.8, 0.25, 0.6), 2.4).data.color = hexcol("#fff0d6")[:3]
    CROWD_ZONE = (-5.5, 5.5, 4.0, 24.0)


def set_outback():
    global CROWD_ZONE
    bright_sky("#8fd0ff", 0.4)
    box("ground", (300, 300, 0.2), (0, 60, -0.1), "#d08a4a", rough=1.0, grunge=0.5)
    box("road", (5, 200, 0.03), (0, 60, 0.01), "#b87842", rough=1.0, grunge=0.5)
    for _ in range(110):
        x, y = rng.uniform(-40, 40), rng.uniform(-6, 90)
        if abs(x) < 4:
            continue
        if rng.random() < 0.18:
            box("trunk", (0.4, 0.4, 3.4), (x, y, 1.7), "#8a6a4a")
            for _k in range(3):
                box("leaf", (rng.uniform(1.6, 3), rng.uniform(1.6, 3), 0.9),
                    (x + rng.uniform(-0.8, 0.8), y, 3.6 + rng.uniform(-0.3, 0.8)), "#7d9a4e", grunge=0.4)
        else:
            z = rng.uniform(0.3, 1.0)
            box("scrub", (z * 1.4, z * 1.4, z), (x, y, z / 2), rng.choice(["#a8a04e", "#8f9a4a", "#c2a04e"]), grunge=0.4)
    for x in range(-60, 61, 12):
        box("mesa", (rng.uniform(9, 14), 8, rng.uniform(3, 9)), (x, 120, 2), "#b5623a", grunge=0.6)
    LANDMARK["glow"].append(box("tank", (3, 3, 3), (9, 45, 6), "#9aa4ad"))
    for x in (7.8, 10.2):
        box("leg", (0.25, 0.25, 5), (x, 45, 2.3), "#6b4a2a")
    LANDMARK["loc"] = (0, 50, 3)
    sun((0.7, 0.3, 0.4), 3.0).data.color = hexcol("#ffe9c4")[:3]
    CROWD_ZONE = (-9, 9, 3.0, 26.0)


def set_woods():
    """The forest in daylight."""
    bright_sky("#bfe3f2", 0.4)
    box("ground", (120, 160, 0.2), (0, 40, -0.1), "#6f8f4a", rough=1.0, grunge=0.8)
    box("path", (3.4, 90, 0.02), (0, 30, 0.01), "#b08a5a", rough=1.0, grunge=0.6)
    for _ in range(150):
        x, y = rng.uniform(-28, 28), rng.uniform(-10, 70)
        if abs(x) < 5:
            continue
        h = rng.uniform(4, 8)
        box("trunk", (0.6, 0.6, h), (x, y, h / 2), "#7a5636", grunge=0.6)
        for k in range(3):
            z = rng.uniform(2.4, 3.8) - k * 0.7
            box("leaf", (z, z, 1.5), (x, y, h - 0.2 + k * 1.2), rng.choice(["#5f9a45", "#78b04f", "#4c8a3d"]), grunge=0.4)
    for _ in range(40):
        x, y = rng.choice((-1, 1)) * rng.uniform(3, 9), rng.uniform(-4, 40)
        box("bush", (1.0, 1.0, 0.7), (x, y, 0.3), rng.choice(["#6aa54a", "#86b858"]), grunge=0.4)
    LANDMARK["glow"].append(box("rock", (3, 2.4, 2.6), (0, 44, 1.2), "#9a958a", grunge=1.0))
    LANDMARK["loc"] = (0, 44, 3)
    sun((0.7, 0.3, 0.5), 2.6).data.color = hexcol("#fff0cc")[:3]


def set_coast():
    """A tropical beach."""
    bright_sky("#9fdcff", 0.4)
    box("sand", (120, 40, 0.4), (0, 2, -0.2), "#ecd6a0", rough=1.0, grunge=0.3)
    box("surf", (120, 1.6, 0.1), (0, 22.6, 0.02), "#f6fcff")
    box("sea", (400, 300, 0.1), (0, 172, 0), "#2fa3c9", rough=0.15)
    for x in list(range(-26, -5, 4)) + list(range(6, 27, 4)):
        y, h = rng.uniform(6, 18), rng.uniform(4, 6)
        box("palm", (0.4, 0.4, h), (x, y, h / 2), "#9a7348")
        for k in range(6):
            a = k * PI / 3
            box("frond", (2.6, 0.5, 0.12), (x + math.cos(a), y + math.sin(a), h), "#4f9f4a", rot=(0, 0.35, a))
    LANDMARK["glow"].append(box("isle", (14, 8, 4), (0, 120, 1), "#5f9a5a", grunge=0.6))
    LANDMARK["loc"] = (0, 60, 3)
    sun((0.7, 0.3, 0.5), 2.8).data.color = hexcol("#fff0d0")[:3]


def set_ward():
    BRIGHT["v"] = True
    CAM_BOUNDS.update(ymin=-9.0, zmax=5.4, xmax=6.0)
    world("#9aa6a6", 0.45)
    box("floor", (15, 50, 0.1), (0, 12, -0.05), "#9b7f5e", rough=0.6, grunge=0.4)
    box("ceil", (15, 50, 0.2), (0, 12, 6), "#e6e2d6")
    for x in (-7, 7):
        box("wall", (0.3, 50, 6), (x, 12, 3), "#dfe4da")
        box("dado", (0.34, 50, 1.4), (x, 12, 0.7), "#7fa39a")
        for y in range(-6, 32, 5):
            box("win", (0.4, 1.6, 2.4), (x, y + 2.5, 3.6), "#e2f2ff", emit=1.2)
            s_ = -1 if x > 0 else 1
            box("bed", (3.0, 1.5, 0.3), (x + s_ * 1.8, y, 0.7), "#f5f5f0")
            box("blanket", (1.9, 1.56, 0.34), (x + s_ * 2.3, y, 0.72), "#7a9cc0")
            box("pillow", (0.6, 1.1, 0.25), (x + s_ * 0.7, y, 0.95), "white")
            box("head", (0.12, 1.6, 1.7), (x + s_ * 0.3, y, 0.85), "#4a4f55")
    box("backwall", (15, 0.3, 6), (0, 34, 3), "#dfe4da")
    LANDMARK["glow"].append(box("door", (2.2, 0.3, 3.4), (0, 33.8, 1.7), "#6b4a2b"))
    LANDMARK["loc"] = (0, 33.8, 2)
    for y in (-3, 6, 15, 24):
        light("AREA", (0, y, 5.8), 520, "#fff6e6", 7)


SETS.update({"woods": set_woods, "coast": set_coast, "palace": set_palace, "old_town": set_old_town, "outback": set_outback, "ward": set_ward,
             "town": set_town, "grand_hall": set_grand_hall, "corridor": set_corridor, "forest": set_forest, "shore": set_shore,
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

# ---------------------------------------------------------------- props: things a shot can put on show
PROP_Y = 6.0  # in front of the main characters, in the aisle


def person(root, loc, shirt, facing=0.0, scale=1.0, skin="skin_light", pants="#2b2b2b", hair="#3a2a1a", hat=None):
    r = empty("person", loc, root)
    r.rotation_euler = (0, 0, facing)
    r.scale = (scale,) * 3
    box("pl", (0.95, 0.46, 0.95), (0, 0, 0.475), pants, r)
    box("pb", (1.0, 0.5, 1.0), (0, 0, 1.45), shirt, r)
    for x in (-0.72, 0.72):
        box("pa", (0.4, 0.42, 0.95), (x, 0, 1.47), shirt, r)
    box("ph", (0.8, 0.76, 0.78), (0, 0, 2.35), skin, r)
    box("phair", (0.86, 0.84, 0.2), (0, 0.02, 2.8), hair, r)
    for x in (-0.17, 0.17):
        box("pe", (0.1, 0.02, 0.15), (x, -0.39, 2.4), "black", r)
    if hat:
        cyl("phat", 0.46, 0.55, (0, 0, 3.1), hat, r)
        cyl("pbrim", 0.68, 0.06, (0, 0, 2.86), hat, r)
    return r


def table(root, w=2.6, h=1.3, d=1.4, color="#6b4326"):
    box("top", (w, d, 0.14), (0, 0, h - 0.07), color, root)
    for x in (-1, 1):
        for y in (-1, 1):
            box("leg", (0.14, 0.14, h), (x * (w / 2 - 0.12), y * (d / 2 - 0.12), h / 2 - 0.05), color, root)


def skull(root, loc, scale=1.0, color="#efe6cf"):
    r = empty("skull", loc, root)
    r.scale = (scale,) * 3
    box("cran", (1.0, 1.1, 0.8), (0, 0, 0.75), color, r)
    box("face", (0.76, 0.9, 0.4), (0, -0.05, 0.25), color, r)
    for x in (-0.23, 0.23):
        box("eye", (0.26, 0.06, 0.26), (x, -0.55, 0.62), "#1b1512", r)
        box("tooth", (0.12, 0.05, 0.16), (x * 0.5, -0.52, 0.12), "#fffaf0", r)
    box("nose", (0.12, 0.06, 0.16), (0, -0.55, 0.4), "#1b1512", r)


def pr_skull(r):
    table(r)
    skull(r, (0, 0, 1.3), 1.25)


def pr_two_skulls(r):
    box("tomb", (4.0, 1.8, 1.1), (0, 0, 0.55), "#cfcabf", r, grunge=0.6)
    skull(r, (-0.85, -0.1, 1.1), 1.1)
    skull(r, (0.85, -0.1, 1.1), 1.1, "#d9c9a0")


def pr_coffin(r):
    box("cof", (1.5, 3.4, 0.9), (0, 0, 0.55), "#6b4326", r, grunge=0.3)
    box("hollow", (1.2, 3.1, 0.1), (0, 0, 0.98), "#1b1512", r)
    box("lid", (1.6, 3.5, 0.16), (1.7, 0.3, 0.75), "#7d5030", r, rot=(0, 0.9, 0.1))
    box("suit", (0.8, 1.1, 0.24), (0, 0.15, 1.05), "#26344d", r)
    box("legs", (0.7, 1.1, 0.2), (0, -0.95, 1.05), "#1b1b1b", r)
    box("pillow", (0.9, 0.6, 0.14), (0, 1.1, 1.05), "white", r)  # no head on it


def pr_bed(r):
    box("frame", (2.2, 3.6, 0.5), (0, 0, 0.35), "#6b4326", r)
    box("straw", (2.0, 3.4, 0.4), (0, 0, 0.8), "#e2c060", r, grunge=0.5)
    box("sheet", (2.06, 2.2, 0.44), (0, -0.55, 0.82), "#8fa9c9", r)
    box("body", (1.0, 2.2, 0.4), (0, -0.4, 1.15), "#8fa9c9", r)
    box("head", (0.7, 0.7, 0.6), (0, 1.1, 1.3), "skin_light", r)
    box("hair", (0.9, 0.5, 0.66), (0, 1.35, 1.3), "#7a4b2a", r)
    skull(r, (1.15, -1.4, 0.45), 0.55)


def pr_robot(r, open_=False):
    if open_:
        for x in (-1.7, 1.7):
            box("side", (0.12, 1.6, 1.8), (x, 0.3, 0.9), "#7a4a26", r)
        box("back", (3.4, 0.1, 1.8), (0, 1.05, 0.9), "#54301a", r)
        box("top", (3.5, 1.7, 0.14), (0, 0.3, 1.85), "#7a4a26", r)
        person(r, (-0.25, 0.15, 0.02), "#d9d2c0", 0.2, 0.6)
        box("candle", (0.1, 0.1, 0.35), (1.0, -0.1, 0.2), "#fffaf0", r)
        box("flame", (0.1, 0.1, 0.18), (1.0, -0.1, 0.48), "#ffb52e", r, emit=8)
    else:
        box("cab", (3.5, 1.7, 1.9), (0, 0.3, 0.95), "#7a4a26", r)
        for x in (-1.1, 0, 1.1):
            box("door", (1.0, 0.06, 1.4), (x, -0.57, 0.95), "#8f5a30", r)
            box("knob", (0.1, 0.1, 0.1), (x + 0.35, -0.63, 0.95), "gold", r, rough=0.2)
    for i in range(8):
        for j in range(8):
            box("sq", (0.16, 0.16, 0.04), (-0.56 + i * 0.16, -0.3 + j * 0.13, 1.94), "white" if (i + j) % 2 else "black", r)
    for i in range(6):
        box("piece", (0.09, 0.09, 0.28), (-0.5 + i * 0.2, -0.2 + (i * 7 % 5) * 0.14, 2.08), "white" if i % 2 else "maroon", r)
    person(r, (0, 1.4, 0.75), "#a3182b", 0, 0.95, "#c98f5f", hair="#f4f0e0", hat="#f4f0e0")


def pr_basin(r):
    table(r, color="#9aa4ad")
    cyl("bowl", 0.95, 0.5, (0, 0, 1.55), "white", r)
    cyl("water", 0.85, 0.06, (0, 0, 1.79), "#7fd0f0", r)
    box("jug", (0.45, 0.45, 0.8), (1.0, 0.35, 1.7), "white", r)
    box("soap", (0.4, 0.26, 0.16), (-1.05, -0.4, 1.38), "#ffe08a", r)


def pr_bars(r, a=4.0, b=1.48, la="DOCTORS", lb="MIDWIVES"):
    """Two columns to compare; the heights are the numbers."""
    for x, h, c, t in ((-1.0, a, "red", la), (1.0, b, "green", lb)):
        box("bar", (1.3, 0.8, h), (x, 0, h / 2), c, r)
        o = sign(t, (x, -0.9, 0.22), (PI / 2, 0, 0), 0.34, "#1b1b1b")
        o.parent = r


def pr_after(r):
    pr_bars(r, 4.0, 0.52, "BEFORE", "AFTER")


def pr_cell(r):
    box("back", (4.4, 0.2, 3.8), (0, 2.2, 1.9), "#6b6d70", r, grunge=0.8)
    for x in (-2.2, 2.2):
        box("side", (0.2, 3.2, 3.8), (x, 0.7, 1.9), "#5d5f62", r, grunge=0.8)
    box("bench", (3.6, 0.8, 0.5), (0, 1.7, 0.5), "#4a4d52", r)
    person(r, (0, 1.1, 0), "#c8743a", 0, 0.95, "skin_light")
    for i in range(9):
        box("bar", (0.1, 0.1, 3.8), (-2.0 + i * 0.5, -0.9, 1.9), "#22252a", r, rough=0.3)
    for z in (0.3, 2.0, 3.6):
        box("rail", (4.2, 0.12, 0.14), (0, -0.9, z), "#22252a", r, rough=0.3)
    box("lock", (0.5, 0.25, 0.5), (0.75, -1.0, 1.7), "gold", r, rough=0.3)


def pr_empty_country(r):
    for i in range(7):
        a = 0.9 * i
        box("palm", (0.25, 0.25, 3.0), (3.2 * math.cos(a), 1.8 + 1.4 * math.sin(a), 1.5), "#7a5a3a", r)
        for k in range(4):
            box("leaf", (1.7, 0.35, 0.1), (3.2 * math.cos(a) + 0.6 * math.cos(k * PI / 2), 1.8 + 1.4 * math.sin(a)
                + 0.6 * math.sin(k * PI / 2), 3.0), "#4f8f4a", r, rot=(0, 0.3, k * PI / 2))
    box("tent", (1.7, 1.7, 1.7), (0, 0.6, 0.15), "#d9cfb4", r, rot=(PI / 4, 0, 0))
    box("crate", (0.8, 0.8, 0.8), (-1.6, -0.2, 0.4), "#8a5a30", r)
    box("crate", (0.6, 0.6, 0.6), (-1.6, -0.2, 1.1), "#9b6a3a", r)


def pr_map(r):
    box("board", (3.6, 0.1, 2.8), (0, 0, 1.9), "#6b4326", r)
    box("paper", (3.3, 0.06, 2.5), (0, -0.07, 1.9), "#f1e2b8", r)
    for x, z, w, h in ((-0.5, 2.1, 1.3, 1.0), (0.3, 1.8, 1.1, 0.9), (0.8, 1.35, 0.7, 0.5)):
        box("land", (w, 0.05, h), (x, -0.11, z), "#7fae5f", r)
    box("city", (0.18, 0.07, 0.18), (0.3, -0.14, 1.9), "red", r)
    o = sign("POYAIS", (0, -0.12, 2.75), (PI / 2, 0, 0), 0.5, "#7a1f2b")
    o.parent = r


def pr_ship(r):
    box("sea", (9, 5, 0.3), (0, 0, 0.15), "#2f7fa8", r, rough=0.2)
    box("hull", (3.6, 1.3, 0.9), (0, 0, 0.75), "#6b4326", r)
    box("bow", (0.92, 0.92, 0.9), (1.8, 0, 0.75), "#6b4326", r, rot=(0, 0, PI / 4))
    for x, h in ((-1.0, 2.6), (0.2, 3.2), (1.3, 2.4)):
        box("mast", (0.1, 0.1, h), (x, 0, 1.2 + h / 2), "#4a2f1a", r)
        box("sail", (0.1, 1.9, h * 0.62), (x + 0.12, 0, 1.4 + h * 0.5), "#f6f0de", r, rot=(0, 0, 0.7))


def pr_banknote(r):
    for i in range(3):
        b = empty("note", (0.15 * i, 0.3 * i, 1.7 + 0.5 * i), r)
        b.rotation_euler = (-0.15, 0, 0.08 * (i - 1))
        box("note", (3.2, 0.05, 1.5), (0, 0, 0), "#d9e3bf", b)
        box("edge", (2.9, 0.06, 1.25), (0, -0.01, 0), "#8aa06a", b)
        box("in", (2.7, 0.07, 1.05), (0, -0.02, 0), "#e8efd2", b)
        cyl("seal", 0.36, 0.1, (0.85, -0.03, 0), "#7a1f2b", b, rot=(PI / 2, 0, 0))
        o = sign("10", (-0.7, -0.09, 0), (PI / 2, 0, 0), 0.7, "#4a5a34")
        o.parent = b


def pr_statues(r):
    cols = ["#e9e2d0", "#d7c7a8", "#c9d8d8", "#e2b9a0", "#b9c9a8"]
    for i in range(5):
        for j in range(3):
            x = (i - 2) * 1.25
            box("plinth", (0.7, 0.7, 0.5), (x, j * 1.6, 0.25), "#9a958a", r, grunge=0.8)
            person(r, (x, j * 1.6, 0.5), cols[(i + j) % 5], 0, 0.62, cols[(i * 2 + j) % 5], cols[(i + 2) % 5], cols[(i + 3) % 5])


def pr_rubble(r):
    for _ in range(46):
        s_ = rng.uniform(0.2, 0.7)
        a, d = rng.uniform(0, 2 * PI), rng.uniform(0, 1.9)
        box("rub", (s_, s_ * rng.uniform(0.6, 1.2), s_ * 0.6), (d * math.cos(a), d * math.sin(a), max(0.15, 1.4 - d * 0.7)
            * rng.uniform(0.3, 1)), rng.choice(["#b5523a", "#cfd6d8", "#9a958a", "#6fa8c0", "#e2d6b8"]), r,
            rot=(rng.uniform(0, 1), rng.uniform(0, 1), rng.uniform(0, 3)))


def pr_bulldozer(r):
    for x in (-0.95, 0.95):
        box("track", (0.5, 3.0, 0.9), (x, 0.4, 0.45), "#22252a", r)
    box("body", (1.6, 2.2, 1.0), (0, 0.3, 1.2), "yellow", r)
    box("cab", (1.4, 1.1, 1.3), (0, 1.0, 2.2), "yellow", r)
    box("glass", (1.1, 0.06, 0.8), (0, 0.42, 2.3), "#bfe6ff", r, rough=0.1)
    box("blade", (3.0, 0.2, 1.2), (0, -1.5, 0.65), "#9aa4ad", r, rot=(0.15, 0, 0))


def emu(root, loc, facing=0.0, scale=1.0):
    r = empty("emu", loc, root)
    r.rotation_euler = (0, 0, facing)
    r.scale = (scale,) * 3
    for x in (-0.25, 0.25):
        box("leg", (0.14, 0.14, 1.2), (x, 0, 0.6), "#8a7a62", r)
        box("foot", (0.22, 0.45, 0.08), (x, -0.12, 0.04), "#6b5d49", r)
    box("body", (1.0, 1.6, 0.95), (0, 0.15, 1.6), "#4f3b2a", r, grunge=0.8)
    box("tail", (0.8, 0.5, 0.7), (0, 1.0, 1.4), "#3b2b1e", r, rot=(-0.4, 0, 0))
    box("neck", (0.26, 0.26, 1.4), (0, -0.7, 2.5), "#5d6f7d", r, rot=(0.12, 0, 0))
    box("head", (0.36, 0.42, 0.34), (0, -0.85, 3.3), "#2f2620", r)
    box("beak", (0.16, 0.32, 0.12), (0, -1.18, 3.26), "#c9a24a", r)
    for x in (-0.19, 0.19):
        box("eye", (0.03, 0.12, 0.12), (x, -0.92, 3.36), "#ff8a2a", r, emit=0.5)


def pr_emu(r):
    emu(r, (0, 0, 0), 0.35, 1.15)


def pr_emus(r):
    for _ in range(26):
        emu(r, (rng.uniform(-6, 6), rng.uniform(0, 16), 0), rng.uniform(-0.8, 0.8), rng.uniform(0.75, 1.05))


def gun(root, loc):
    r = empty("gun", loc, root)
    for x in (-0.3, 0.3):
        box("leg", (0.08, 0.08, 0.9), (x, -0.2, 0.4), "#3b3f45", r, rot=(0, x, 0))
    cyl("barrel", 0.13, 1.8, (0, -0.6, 0.9), "#2c3036", r, rot=(PI / 2, 0, 0))
    cyl("drum", 0.36, 0.14, (0, 0.2, 1.1), "#2c3036", r)
    box("stock", (0.14, 0.7, 0.2), (0, 0.65, 0.85), "#7a4a26", r)


def pr_soldiers(r):
    for x in (-1.5, 0, 1.5):
        person(r, (x, 0.6 + abs(x) * 0.3, 0), "#a08a55", 0, 1.0, "skin_light", "#8a7648", hat="#8a7648")
    gun(r, (-0.75, -0.6, 0))
    gun(r, (0.75, -0.6, 0))


def vehicle(root, body, truck):
    for x in (-0.95, 0.95):
        for y in (-1.3, 1.4):
            cyl("wheel", 0.5, 0.25, (x, y, 0.5), "#22252a", root, rot=(0, PI / 2, 0))
            cyl("hub", 0.2, 0.28, (x, y, 0.5), "#cfc7b0", root, rot=(0, PI / 2, 0))
    box("chassis", (1.7, 3.8, 0.35), (0, 0, 0.75), body, root)
    box("hood", (1.2, 1.1, 0.75), (0, -1.3, 1.25), body, root)
    box("grille", (0.9, 0.06, 0.6), (0, -1.88, 1.2), "#b8bec4", root, rough=0.2)
    for x in (-0.6, 0.6):
        cyl("lamp", 0.18, 0.15, (x, -1.9, 1.35), "#fff6d0", root, rot=(PI / 2, 0, 0))
    if truck:
        box("cab", (1.6, 0.9, 1.3), (0, -0.4, 1.55), body, root)
        box("bed", (1.8, 2.0, 0.6), (0, 1.0, 1.2), "#7a5a34", root)
        gun(root, (0, 1.1, 1.4))
    else:
        box("tub", (1.6, 2.1, 0.7), (0, 0.6, 1.25), body, root)
        box("seat", (1.3, 0.3, 0.8), (0, 1.3, 1.7), "#3a2a1a", root)
        person(root, (-0.38, 0.9, 0.85), "#e8e4d8", 0, 0.62)
        person(root, (0.38, 0.9, 0.85), "white", 0, 0.62, hair="#7a4b2a")


def pr_truck(r):
    vehicle(r, "#6f7a4a", True)


def pr_car(r):
    vehicle(r, "#7a1f2b", False)


def pr_apples(r):
    box("crate", (2.4, 1.6, 1.0), (0, 0, 0.5), "#a8743f", r)
    for i in range(14):
        c = "#6b4a1e" if i % 3 == 0 else "#b8322a"
        box("apple", (0.42, 0.42, 0.4), (-0.9 + (i % 5) * 0.45, -0.5 + (i // 5) * 0.5, 1.15), c, r, rot=(0, 0, i))


def pr_poison(r):
    table(r)
    cyl("bottle", 0.42, 1.1, (-0.5, 0, 1.85), "#3f7a4a", r)
    cyl("neck", 0.16, 0.5, (-0.5, 0, 2.6), "#3f7a4a", r)
    box("label", (0.5, 0.05, 0.5), (-0.5, -0.42, 1.85), "white", r)
    skull(r, (-0.5, -0.44, 1.68), 0.3, "#1b1b1b")
    for x in (0.4, 0.85):
        cyl("egg", 0.2, 0.36, (x, -0.1, 1.5), "#fff4e0", r)


def pr_dog(r):
    box("body", (0.7, 1.6, 0.7), (0, 0.2, 1.0), "#7a5a3a", r)
    for x in (-0.24, 0.24):
        for y in (-0.4, 0.8):
            box("leg", (0.18, 0.18, 0.8), (x, y, 0.4), "#6b4e32", r)
        box("ear", (0.18, 0.12, 0.35), (x, -0.75, 1.95), "#4a3522", r)
    box("head", (0.66, 0.6, 0.6), (0, -0.85, 1.5), "#7a5a3a", r)
    box("snout", (0.36, 0.4, 0.28), (0, -1.3, 1.36), "#5d4229", r)
    box("teeth", (0.3, 0.05, 0.08), (0, -1.51, 1.26), "white", r)
    for x in (-0.16, 0.16):
        box("eye", (0.1, 0.03, 0.1), (x, -1.16, 1.62), "#ffd23a", r, emit=0.6)
    box("tail", (0.14, 0.8, 0.14), (0, 1.3, 1.4), "#6b4e32", r, rot=(0.7, 0, 0))


def pr_newspaper(r):
    box("page", (2.9, 0.08, 3.7), (0, 0, 2.0), "#f3eedf", r, rot=(-0.08, 0, 0))
    o = sign("DAILY BULLETIN", (0, 0.03, 3.45), (PI / 2 - 0.08, 0, 0), 0.3, "#1b1b1b")
    o.parent = r
    o = sign("EMPEROR!", (0, -0.01, 2.9), (PI / 2 - 0.08, 0, 0), 0.52, "#1b1b1b")
    o.parent = r
    box("photo", (1.1, 0.05, 1.3), (-0.7, -0.1, 1.75), "#8a857a", r, rot=(-0.08, 0, 0))
    for i in range(9):
        box("ln", (1.1, 0.04, 0.07), (0.7, -0.12 + i * 0.012, 2.35 - i * 0.16), "#8a857a", r)


def pr_rice(r):
    for x, y, z in ((-1.1, 0, 0), (0, 0, 0), (1.1, 0, 0), (-0.55, 0, 0.75), (0.55, 0, 0.75), (0, 0, 1.5)):
        box("sack", (1.0, 0.8, 0.72), (x, y, z + 0.38), "#d9c39a", r, grunge=0.4)
        box("tie", (0.3, 0.3, 0.14), (x, -0.42, z + 0.4), "#b0905a", r)


def pr_tower(r):
    """The Eiffel Tower."""
    r = empty("tower", (0, 0, 0), r)
    r.scale = (0.76,) * 3
    c = "#7a5236"
    box("base", (4.4, 4.4, 0.1), (0, 0, 0.05), "#b9b2a2", r)
    for (z0, w0), (z1, w1) in (((0.1, 1.7), (1.3, 0.95)), ((1.3, 0.95), (2.4, 0.5)), ((2.4, 0.5), (4.4, 0.1))):
        h, lean = z1 - z0, math.atan2(w0 - w1, z1 - z0)
        for x in (-1, 1):
            for y in (-1, 1):
                box("leg", (0.26 * w0 ** 0.5 + 0.06,) * 2 + (h * 1.08,), (x * (w0 + w1) / 2, y * (w0 + w1) / 2, (z0 + z1) / 2),
                    c, r, rot=(y * lean, -x * lean, 0))
        box("deck", (w1 * 2 + 0.4, w1 * 2 + 0.4, 0.14), (0, 0, z1), "#8f6344", r)
    for y in (-1.33, 1.33):
        box("arch", (2.3, 0.12, 0.16), (0, y, 0.75), c, r)
    box("top", (0.09, 0.09, 0.9), (0, 0, 4.8), c, r)


def pr_scrap(r):
    for _ in range(38):
        a, d = rng.uniform(0, 2 * PI), rng.uniform(0, 1.7)
        box("beam", (rng.uniform(1.0, 2.2), 0.16, 0.16), (d * math.cos(a), d * math.sin(a), max(0.15, 1.7 - d)
            * rng.uniform(0.2, 1)),
            rng.choice(["#7a5236", "#8f6344", "#5e4634", "#a0623c"]), r,
            rot=(rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5), rng.uniform(0, 3)))


def pr_letter(r):
    b = empty("letter", (0, 0, 2.0), r)
    b.rotation_euler = (-0.1, 0, 0.05)
    box("page", (2.7, 0.06, 3.5), (0, 0, 0), "#f6f0dd", b)
    for x, c in ((-0.35, "#2a4fa0"), (0, "white"), (0.35, "#c0272d")):
        box("flag", (0.35, 0.05, 0.5), (x, -0.05, 1.3), c, b)
    for i in range(9):
        box("ln", (2.0 if i % 4 != 3 else 1.1, 0.04, 0.07), (0 if i % 4 != 3 else -0.45, -0.05, 0.75 - i * 0.2), "#7d786c", b)
    cyl("seal", 0.36, 0.1, (0.75, -0.05, -1.25), "#a3182b", b, rot=(PI / 2, 0, 0))


def pr_meat(r):
    """Chunks of meat, on the ground and still falling."""
    for i in range(46):
        w = rng.uniform(0.2, 0.42)
        z = 0.12 if i < 24 else rng.uniform(0.8, 4.6)
        o = empty("chunk", (rng.uniform(-2.4, 2.4), rng.uniform(-1.6, 3.0), z), r)
        o.rotation_euler = (0, 0, 0) if i < 24 else [rng.uniform(0, 3) for _ in range(3)]
        box("meat", (w * 1.3, w, 0.18), (0, 0, 0), rng.choice(["#b5383a", "#c9504a", "#9c2c30"]), o, rough=0.4)
        box("fat", (w * 1.32, w * 0.25, 0.19), (0, 0, 0), "#f2d9cc", o)


def pr_plate(r):
    table(r)
    cyl("plate", 0.95, 0.08, (0, 0, 1.36), "white", r)
    for x, a in ((-0.3, 0.3), (0.3, -0.4)):
        box("meat", (0.55, 0.42, 0.2), (x, 0, 1.5), "#a8402f", r, rot=(0, 0, a))
        box("fat", (0.56, 0.1, 0.21), (x, 0, 1.5), "#f2d9cc", r, rot=(0, 0, a))
    box("fork", (0.08, 0.9, 0.04), (-1.1, -0.1, 1.34), "#c3cad3", r, rough=0.2)
    box("knife", (0.1, 0.9, 0.04), (1.1, -0.1, 1.34), "#c3cad3", r, rough=0.2)


def vulture(root, loc, facing=0.0, scale=1.0):
    r = empty("vulture", loc, root)
    r.rotation_euler = (0, 0, facing)
    r.scale = (scale,) * 3
    box("body", (0.7, 1.4, 0.6), (0, 0, 0), "#2a2522", r)
    for x in (-1, 1):
        box("wing", (1.5, 0.8, 0.1), (x * 0.95, 0.05, 0.25), "#2a2522", r, rot=(0, -x * 0.3, 0))
        box("tip", (0.8, 0.55, 0.08), (x * 1.95, 0.12, 0.42), "#4a423c", r)
        box("eye", (0.04, 0.09, 0.09), (x * 0.17, -1.12, 0.12), "#ffd23a", r, emit=0.4)
    box("tail", (0.6, 0.6, 0.08), (0, 0.9, 0), "#4a423c", r)
    box("ruff", (0.5, 0.25, 0.45), (0, -0.75, 0.05), "#e6ded0", r)
    box("head", (0.32, 0.5, 0.32), (0, -1.05, 0.05), "#d0625a", r)
    box("beak", (0.14, 0.3, 0.14), (0, -1.4, -0.03), "#e9d9b0", r)


def pr_vultures(r):
    for x, y, z, a in ((0, 0, 2.2, 0.3), (-1.5, 2.2, 3.0, -0.4), (1.6, 2.6, 2.7, 0.6)):
        vulture(r, (x, y, z), a, 0.75)
    for i in range(7):  # what they brought up
        box("meat", (0.26, 0.2, 0.16), (0.35 + rng.uniform(-0.2, 0.2), -1.05 + rng.uniform(-0.2, 0.2), 1.85 - i * 0.26), "#b5383a",
            r, rot=(i, i * 0.7, 0))


def pr_spies(r):
    """27 people who are not there: grey, without faces."""
    for i in range(27):
        q = empty("nobody", ((i % 9 - 4) * 0.47, (i // 9) * 1.0, (i // 9) * 0.85), r)
        q.scale = (0.3,) * 3
        c = "#9fb0c2" if i % 2 else "#8496aa"
        box("pl", (0.95, 0.46, 0.95), (0, 0, 0.475), c, q)
        box("pb", (1.6, 0.5, 1.0), (0, 0, 1.45), c, q)
        box("ph", (0.8, 0.76, 0.78), (0, 0, 2.35), c, q)
        cyl("hat", 0.42, 0.36, (0, 0, 2.95), "#5c6b7c", q)
        cyl("brim", 0.66, 0.06, (0, 0, 2.78), "#5c6b7c", q)
        o = sign("?", (0, -0.42, 2.35), (PI / 2, 0, 0), 0.7, "#ffd23a")
        o.parent = q


def pr_spy_desk(r):
    table(r, 3.4)
    box("guide", (0.9, 1.1, 0.14), (-1.0, -0.05, 1.38), "#a3182b", r, rot=(0, 0, 0.2))
    o = sign("BRITAIN", (-1.0, -0.05, 1.47), (0, 0, 0.2), 0.19, "white")
    o.parent = r
    box("paper", (0.7, 0.9, 0.03), (0.1, -0.15, 1.33), "white", r, rot=(0, 0, -0.15))
    for i in range(5):
        box("ln", (0.5, 0.05, 0.02), (0.1, 0.15 - i * 0.14, 1.355), "#7d786c", r, rot=(0, 0, -0.15))
    box("pen", (0.06, 0.6, 0.06), (0.55, -0.2, 1.36), "#22252a", r, rot=(0, 0, -0.5))
    box("radio", (1.0, 0.6, 0.8), (1.1, 0.25, 1.72), "#5a4632", r)
    box("dial", (0.7, 0.04, 0.25), (1.1, -0.07, 1.9), "#ffe6a8", r, emit=1.0)
    for x in (0.85, 1.35):
        cyl("knob", 0.09, 0.08, (x, -0.09, 1.52), "#d9c39a", r, rot=(PI / 2, 0, 0))


def pr_medals(r):
    """One from each side."""
    for x, ribbon, c, t in ((-1.05, "#22252a", "#33373d", "GERMANY"), (1.05, "#c9788f", "#e3e6ea", "BRITAIN")):
        box("ribbon", (0.62, 0.08, 1.3), (x, 0, 3.0), ribbon, r)
        box("stripe", (0.16, 0.1, 1.3), (x, 0, 3.0), "white" if x < 0 else "#9aa4ad", r)
        for a in (0, PI / 2):
            box("cross", (1.5, 0.14, 0.42), (x, 0, 1.75), "#dfe3e8", r, rot=(0, a, 0), rough=0.25)
            box("cross", (1.36, 0.18, 0.3), (x, 0, 1.75), c, r, rot=(0, a, 0), rough=0.3)
        o = sign(t, (x, -0.1, 0.6), (PI / 2, 0, 0), 0.4, "#ffd23a")
        o.parent = r


def bear(root, loc, facing=0.0, scale=1.0, carry=False, cap=False):
    """A brown bear standing up."""
    r = empty("bear", loc, root)
    r.rotation_euler = (0, 0, facing)
    r.scale = (scale,) * 3
    fur, dark, tan = "#7a4f2e", "#5e3b22", "#c49a68"
    for x in (-0.42, 0.42):
        box("leg", (0.62, 0.7, 0.9), (x, 0, 0.45), dark, r)
        box("foot", (0.62, 0.9, 0.22), (x, -0.18, 0.11), dark, r)
        box("ear", (0.28, 0.16, 0.28), (x, 0.02, 3.62), dark, r)
        box("eye", (0.13, 0.03, 0.16), (x * 0.55, -0.57, 3.12), "black", r)
        if carry:
            box("arm", (0.42, 1.3, 0.46), (x * 1.95, -0.6, 1.75), dark, r)
        else:
            box("arm", (0.42, 0.5, 1.3), (x * 2.1, -0.05, 1.7), dark, r, rot=(0, -x * 0.5, 0))
    box("body", (1.5, 1.1, 1.7), (0, 0, 1.65), fur, r, grunge=0.3)
    box("belly", (1.0, 0.06, 1.2), (0, -0.56, 1.55), tan, r)
    box("head", (1.15, 1.05, 1.0), (0, -0.05, 3.0), fur, r)
    box("snout", (0.56, 0.4, 0.4), (0, -0.7, 2.82), tan, r)
    box("nose", (0.24, 0.1, 0.16), (0, -0.92, 2.94), "black", r)
    if carry:
        box("crate", (1.5, 0.8, 0.75), (0, -1.15, 1.8), "#6f7a4a", r)
        o = sign("AMMO", (0, -1.57, 1.8), (PI / 2, 0, 0), 0.36, "white")
        o.parent = r
    if cap:
        box("cap", (0.95, 0.8, 0.26), (0, 0, 3.6), "#8a7648", r)
        box("badge", (0.2, 0.05, 0.2), (0, -0.41, 3.62), "white", r)
    return r


def pr_cub(r):
    box("sack", (1.7, 1.3, 0.6), (0, 0.1, 0.3), "#c9a86a", r, grunge=0.4)
    bear(r, (0, 0, 0.45), 0.2, 0.55)


def pr_bear(r):
    bear(r, (0, 0, 0), 0.2, 1.05, cap=True)


def pr_bear_crate(r):
    bear(r, (0, 0.3, 0), 0.35, 1.05, carry=True, cap=True)
    for x, y, z in ((-2.0, 1.3, 0), (-2.0, 1.3, 0.75), (2.1, 1.6, 0)):
        box("crate", (1.4, 0.8, 0.72), (x, y, z + 0.37), "#6f7a4a", r)


def pr_bear_friends(r):
    bear(r, (0, 0.2, 0), 0, 1.0, cap=True)
    for x in (-1.75, 1.75):
        person(r, (x, 0.3, 0), "#a08a55", -x * 0.12, 0.95, "skin_light", "#8a7648", hat="#8a7648")


def pr_warship(r):
    r = empty("warship", (0, 0, 0), r)
    r.scale = (0.72,) * 3
    box("sea", (9, 5, 0.3), (0, 0, 0.15), "#2f7fa8", r, rough=0.2)
    box("hull", (4.4, 1.3, 0.9), (0, 0, 0.7), "#6f7a84", r)
    box("bow", (0.92, 0.92, 0.9), (2.2, 0, 0.7), "#6f7a84", r, rot=(0, 0, PI / 4))
    box("deck", (2.2, 1.0, 0.7), (-0.2, 0, 1.5), "#9aa4ad", r)
    box("bridge", (0.9, 0.9, 0.7), (0.4, 0, 2.2), "#b8c0c7", r)
    for x in (-0.9, -0.3):
        cyl("funnel", 0.22, 1.1, (x, 0, 2.3), "#a3182b", r)


def pr_no_pets(r):
    box("post", (0.16, 0.16, 2.2), (0, 0.05, 1.1), "#6b4326", r)
    box("board", (3.2, 0.12, 1.7), (0, 0, 2.7), "#a3182b", r)
    box("in", (3.0, 0.14, 1.5), (0, 0, 2.7), "white", r)
    for t, z in (("NO PETS", 2.95), ("ON BOARD", 2.4)):
        o = sign(t, (0, -0.1, z), (PI / 2, 0, 0), 0.5, "#a3182b")
        o.parent = r


def diamond(root, loc, scale=1.0):
    r = empty("diamond", loc, root)
    r.scale = (scale,) * 3
    for w, z, h in ((1.5, 0.95, 0.12), (1.9, 0.82, 0.16), (1.5, 0.62, 0.24), (1.0, 0.4, 0.22), (0.5, 0.18, 0.22)):
        for a in (0, PI / 4):
            box("facet", (w * 0.76, w * 0.76, h), (0, 0, z), "#e6f8ff" if a else "#b5e6fb", r, rough=0.05, emit=0.35,
                rot=(0, 0, a))


def pr_diamond(r):
    cyl("cushion", 1.3, 0.5, (0, 0, 0.9), "#7a1f2b", r)
    cyl("stand", 0.9, 0.7, (0, 0, 0.35), "gold", r)
    diamond(r, (0, 0, 1.15), 1.25)


def pr_shoe(r):
    """An old shoe with something in it."""
    table(r, 3.2, 1.0)
    box("sole", (1.0, 2.5, 0.16), (0, 0, 1.1), "#3a2a1a", r, rot=(0, 0, 0.9))
    q = empty("shoe", (0, 0, 1.15), r)
    q.rotation_euler = (0, 0, 0.9)
    box("toe", (0.95, 1.2, 0.55), (0, -0.6, 0.3), "#6b4a2e", q, grunge=0.8)
    for x in (-0.42, 0.42):
        box("side", (0.12, 1.2, 0.9), (x, 0.6, 0.48), "#6b4a2e", q, grunge=0.8)
    box("heel", (0.95, 0.14, 1.1), (0, 1.18, 0.55), "#5a3c24", q, grunge=0.8)
    box("cloth", (0.7, 1.0, 0.3), (0, 0.55, 0.6), "#d9cfb4", q, grunge=0.8)
    diamond(q, (0, 0.5, 0.75), 0.5)


def pr_paperweight(r):
    table(r, 3.4)
    for x, a in ((-0.7, 0.15), (0.35, -0.1)):
        for k in range(4):
            box("paper", (1.0, 1.25, 0.03), (x, 0, 1.32 + k * 0.035), "white" if k % 2 else "#f1e9d2", r,
                rot=(0, 0, a + k * 0.06))
    for i in range(6):
        box("ln", (0.7, 0.05, 0.02), (-0.7, 0.4 - i * 0.16, 1.45), "#7d786c", r, rot=(0, 0, 0.33))
    diamond(r, (0.35, -0.05, 1.45), 0.5)
    cyl("ink", 0.2, 0.3, (1.35, 0.3, 1.45), "#1f3fd0", r)


def pizza(root, loc, scale=1.0, rot=(0, 0, 0)):
    r = empty("pizza", loc, root)
    r.scale = (scale,) * 3
    r.rotation_euler = rot
    cyl("crust", 1.0, 0.14, (0, 0, 0.07), "#d79a4b", r)
    cyl("cheese", 0.86, 0.06, (0, 0, 0.16), "#ffd75a", r)
    for i in range(8):
        a, d = i * 2.4, 0.2 + 0.07 * i
        box("mushroom", (0.2, 0.13, 0.05), (d * math.cos(a), d * math.sin(a), 0.21), "#efe3d0", r, rot=(0, 0, a))
        box("stalk", (0.07, 0.14, 0.05), (d * math.cos(a), d * math.sin(a) - 0.1, 0.21), "#cdb89a", r)


def pr_pizza(r):
    table(r)
    pizza(r, (0, 0.1, 1.55), 1.15, (0.45, 0, 0))


def pr_pizza_pile(r):
    for i, x in enumerate((-1.5, 0, 1.5)):
        for k in range(13 if x == 0 else 9):
            pizza(r, (x + rng.uniform(-0.06, 0.06), 0.4 * abs(x), k * 0.2), 0.7)
    pizza(r, (0, -0.1, 2.75), 0.75, (1.1, 0, 0))


def pr_pizza_grave(r):
    for x, y, w, d in ((0, 1.9, 5.0, 0.8), (0, -1.5, 5.0, 0.5), (-2.1, 0.2, 0.8, 3.2), (2.1, 0.2, 0.8, 3.2)):
        box("earth", (w, d, 0.7), (x, y, 0.35), "#7a5434", r, grunge=0.8)
    box("pit", (3.5, 3.0, 0.1), (0, 0.2, 0.08), "#3a281a", r, rough=1.0)
    for _ in range(26):
        pizza(r, (rng.uniform(-1.3, 1.3), rng.uniform(-0.8, 1.2), rng.uniform(0.1, 0.45)), 0.42,
              (rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), 0))


def pr_dump_truck(r):
    q = empty("truck", (0.6, 0.6, 0), r)
    q.rotation_euler = (0, 0, 2.3)
    for x in (-0.8, 0.8):
        for y in (-1.3, 0.9, 1.6):
            cyl("wheel", 0.42, 0.3, (x, y, 0.42), "#22252a", q, rot=(0, PI / 2, 0))
    box("chassis", (1.4, 4.0, 0.25), (0, 0, 0.7), "#3a3f45", q)
    box("cab", (1.6, 1.1, 1.3), (0, -1.4, 1.45), "#c0392b", q)
    box("glass", (1.3, 0.06, 0.5), (0, -1.97, 1.7), "#bfe6ff", q, rough=0.1)
    tip = empty("tip", (0, 1.9, 0.9), q)
    tip.rotation_euler = (0.6, 0, 0)
    box("bed", (1.7, 2.6, 0.12), (0, -1.3, 0), "#e0a526", tip)
    for x in (-0.8, 0.8):
        box("side", (0.1, 2.6, 0.7), (x, -1.3, 0.35), "#e0a526", tip)
    box("front", (1.7, 0.1, 0.7), (0, -2.6, 0.35), "#e0a526", tip)
    for i in range(9):
        pizza(tip, ((i % 2 - 0.5) * 0.7, -2.1 + i * 0.27, 0.15 + (i % 3) * 0.12), 0.38)
    for i in range(8):
        pizza(r, (-1.0 + rng.uniform(-0.6, 0.6), -0.9 + rng.uniform(-0.5, 0.5), 0.02 + i * 0.09), 0.4,
              (rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), 0))


def pr_mushroom_can(r):
    table(r)
    cyl("can", 0.75, 1.5, (0, 0, 2.05), "#c3cad3", r)
    cyl("label", 0.77, 0.95, (0, 0, 2.05), "#3f7a4a", r)
    cyl("lid", 0.68, 0.16, (0, 0, 2.86), "#dfe3e8", r)  # swollen
    o = sign("MUSHROOMS", (0, -0.8, 2.25), (PI / 2, 0, 0), 0.24, "white")
    o.parent = r
    skull(r, (0, -0.55, 1.62), 0.32, "#fffaf0")


def pr_mice(r):
    table(r, 3.0)
    pizza(r, (0.75, 0, 1.3), 0.5)
    for x, y, a in ((-0.95, -0.15, 1.2), (-0.2, 0.3, 1.8)):
        q = empty("mouse", (x, y, 1.3), r)
        q.rotation_euler = (0, 0, a)
        box("body", (0.42, 0.7, 0.36), (0, 0, 0.2), "white", q)
        box("head", (0.32, 0.32, 0.28), (0, -0.46, 0.22), "white", q)
        box("nose", (0.08, 0.06, 0.08), (0, -0.64, 0.2), "#ff9db0", q)
        box("tail", (0.05, 0.7, 0.05), (0, 0.65, 0.1), "#ff9db0", q)
        for e in (-0.13, 0.13):
            box("ear", (0.16, 0.05, 0.18), (e, -0.36, 0.43), "#ffc4cf", q)
            box("eye", (0.05, 0.05, 0.07), (e, -0.61, 0.29), "black", q)


def pr_flowers(r):
    box("mound", (3.6, 2.2, 0.4), (0, 0.6, 0.2), "#7a5434", r, grunge=0.8)
    for i in range(22):  # a wreath, standing up
        a = 2 * PI * i / 22
        x, z = 1.05 * math.cos(a), 1.75 + 1.05 * math.sin(a)
        box("leaf", (0.5, 0.2, 0.5), (x, 0.1, z), "#3f7a4a", r, rot=(0, a, 0))
        box("flower", (0.3, 0.2, 0.3), (x, -0.08, z), "#d62f3a" if i % 2 else "white", r, rot=(0, a + 0.4, 0))
    for x in (-0.6, 0.6):
        box("stand", (0.1, 0.1, 1.2), (x, 0.3, 0.6), "#5a3a22", r)


def baboon(root, loc, facing=0.0, scale=1.0, reach=False):
    r = empty("baboon", loc, root)
    r.rotation_euler = (0, 0, facing)
    r.scale = (scale,) * 3
    fur, dark, face = "#8a7a5a", "#6b5d43", "#4a4038"
    for x in (-0.28, 0.28):
        box("leg", (0.36, 0.42, 0.9), (x, 0, 0.45), dark, r)
        box("foot", (0.36, 0.6, 0.14), (x, -0.14, 0.07), face, r)
        if reach:
            box("arm", (0.28, 1.1, 0.28), (x * 2.1, -0.5, 1.75), dark, r, rot=(-0.15, 0, 0))
            box("hand", (0.3, 0.26, 0.3), (x * 2.1, -1.1, 1.83), face, r)
        else:
            box("arm", (0.28, 0.34, 1.3), (x * 2.2, -0.05, 1.45), dark, r)
            box("hand", (0.3, 0.32, 0.24), (x * 2.2, -0.05, 0.75), face, r)
        box("ear", (0.14, 0.14, 0.24), (x * 1.55, 0, 2.55), face, r)
        box("eye", (0.11, 0.03, 0.12), (x * 0.55, -0.45, 2.62), "#ffb52e", r)
        box("pupil", (0.05, 0.04, 0.08), (x * 0.55, -0.46, 2.62), "black", r)
    box("body", (0.95, 0.7, 1.2), (0, 0, 1.45), fur, r, grunge=0.5)
    box("mane", (1.05, 0.8, 0.5), (0, 0.04, 2.0), "#9c8c6a", r, grunge=0.5)
    box("head", (0.76, 0.76, 0.7), (0, -0.04, 2.55), fur, r)
    box("brow", (0.6, 0.1, 0.12), (0, -0.45, 2.76), dark, r)
    box("snout", (0.4, 0.62, 0.34), (0, -0.7, 2.36), face, r)
    box("nose", (0.2, 0.06, 0.1), (0, -1.02, 2.46), "black", r)
    box("tail", (0.12, 0.12, 1.0), (0, 0.55, 1.3), dark, r, rot=(0.7, 0, 0))
    return r


def pr_baboon(r):
    baboon(r, (0, 0, 0), 0.25, 1.15)


def pr_levers(r):
    """A baboon at the railway signals."""
    box("frame", (3.4, 0.7, 0.5), (0, -0.9, 0.25), "#3b3f45", r)
    for i, x in enumerate((-1.3, -0.65, 0, 0.65, 1.3)):
        box("lever", (0.1, 0.1, 1.7), (x, -0.9, 1.1), "#c3cad3", r, rough=0.25, rot=(0.35 if i == 3 else -0.05, 0, 0))
        box("grip", (0.16, 0.16, 0.36), (x, -1.15 if i == 3 else -0.86, 1.95), ("red", "blue", "yellow", "red", "green")[i], r)
    baboon(r, (0, 0.35, 0), 0, 1.1, reach=True)
    box("post", (0.16, 0.16, 4.2), (1.9, 1.6, 2.1), "white", r)
    box("arm", (1.4, 0.1, 0.34), (1.3, 1.5, 3.9), "red", r, rot=(0, 0.35, 0))
    box("lamp", (0.3, 0.2, 0.3), (1.9, 1.45, 3.5), "#5dff9b", r, emit=2)


def pr_cart(r):
    """The baboon pushes the signalman along the rails on a little cart."""
    q = empty("cart", (0, 0, 0), r)
    q.rotation_euler = (0, 0, 0.75)
    for x in (-0.75, 0.75):
        box("rail", (0.12, 9.0, 0.12), (x, 0, 0.06), "#8f969e", q, rough=0.3)
        for y in (-1.5, -0.1):
            cyl("wheel", 0.3, 0.14, (x, y, 0.4), "#3b3f45", q, rot=(0, PI / 2, 0))
    for y in range(-4, 5):
        box("sleeper", (2.2, 0.3, 0.06), (0, y, 0.03), "#5a3a22", q)
    box("deck", (1.7, 2.2, 0.16), (0, -0.8, 0.65), "#a8743f", q)
    box("lap", (0.95, 0.9, 0.4), (0, -0.85, 0.95), "#2b2b2b", q)
    box("body", (1.0, 0.5, 1.0), (0, -0.6, 1.6), "#2f4a7a", q)
    for x in (-0.7, 0.7):
        box("arm", (0.36, 0.42, 0.95), (x, -0.6, 1.6), "#2f4a7a", q)
    box("head", (0.8, 0.76, 0.78), (0, -0.6, 2.5), "skin_light", q)
    box("cap", (0.9, 0.95, 0.22), (0, -0.66, 2.95), "#1f2a44", q)
    box("beard", (0.6, 0.1, 0.3), (0, -1.0, 2.25), "#7a4b2a", q)
    for x in (-0.17, 0.17):
        box("eye", (0.1, 0.02, 0.15), (x, -0.99, 2.55), "black", q)
    baboon(q, (0, 1.35, 0), 0, 0.95, reach=True)


def pr_pay(r):
    table(r)
    cyl("bottle", 0.32, 1.0, (0.45, 0, 1.8), "#6b3f1a", r)
    cyl("neck", 0.12, 0.5, (0.45, 0, 2.5), "#6b3f1a", r)
    cyl("cap", 0.14, 0.08, (0.45, 0, 2.78), "gold", r)
    box("label", (0.44, 0.05, 0.45), (0.45, -0.31, 1.8), "#f3e6c0", r)
    o = sign("BEER", (0.45, -0.35, 1.8), (PI / 2, 0, 0), 0.17, "#7a1f2b")
    o.parent = r
    for x, n in ((-0.75, 5), (-0.3, 3)):
        for k in range(n):
            cyl("coin", 0.2, 0.07, (x, -0.2, 1.35 + k * 0.08), "gold" if k % 2 else "#d9b24a", r)


def stamp(root, loc, color="#c0272d", rot=(0, 0, 0)):
    q = empty("stamp", loc, root)
    q.rotation_euler = rot
    box("edge", (0.34, 0.03, 0.4), (0, 0, 0), "white", q)
    box("ink", (0.26, 0.04, 0.32), (0, -0.01, 0), color, q)


def pr_baby_parcel(r):
    """A baby on the post office scales."""
    table(r, 3.0)
    box("scales", (1.7, 1.1, 0.4), (0, 0, 1.5), "#3f6f5a", r)
    cyl("dial", 0.17, 0.05, (0, -0.57, 1.5), "white", r, rot=(PI / 2, 0, 0))
    box("pan", (2.0, 1.2, 0.08), (0, 0, 1.76), "#c3cad3", r, rough=0.2)
    box("blanket", (1.5, 0.8, 0.55), (-0.15, 0, 2.08), "#bfe0f5", r)
    box("string", (0.07, 0.83, 0.58), (-0.4, 0, 2.08), "#8a5a30", r)
    box("head", (0.56, 0.6, 0.56), (0.85, 0, 2.12), "skin_light", r)
    box("cap", (0.3, 0.66, 0.62), (1.1, 0, 2.14), "white", r)
    for z in (2.0, 2.24):  # lying down, facing us
        box("eye", (0.09, 0.03, 0.09), (0.8, -0.31, z), "black", r)
    stamp(r, (0.2, -0.42, 2.1))
    stamp(r, (-0.7, -0.42, 2.1), "#2a4fa0")


def pr_stamped_girl(r):
    q = person(r, (0, 0, 0), "#8a3f5a", 0, 1.1, hair="#7a4b2a", pants="#8a3f5a")
    box("coat", (1.12, 0.6, 1.0), (0, 0, 0.75), "#8a3f5a", q)
    box("bow", (0.5, 0.2, 0.2), (0.25, -0.3, 2.98), "#ffd23a", q)
    for x, z, c in ((-0.26, 1.7, "#c0272d"), (0.12, 1.7, "#2a4fa0"), (-0.26, 1.24, "#3f7a4a"), (0.12, 1.24, "#c0272d")):
        stamp(q, (x, -0.32, z), c)
    box("case", (0.8, 0.35, 0.6), (1.25, -0.1, 0.3), "#7a5636", r)


def pr_train(r):
    q = empty("train", (0.3, 1.2, 0), r)
    q.rotation_euler = (0, 0, 0.6)
    q.scale = (0.85,) * 3
    for x in (-0.6, 0.6):
        box("rail", (0.12, 14, 0.1), (x, 2, 0.05), "#8f969e", q)
        for y in (-1.3, -0.4, 0.5):
            cyl("wheel", 0.4, 0.14, (x * 1.15, y, 0.5), "#a3182b", q, rot=(0, PI / 2, 0))
        for y in (3.0, 5.4):
            cyl("wheel", 0.32, 0.14, (x * 1.15, y, 0.42), "#22252a", q, rot=(0, PI / 2, 0))
    cyl("boiler", 0.62, 2.6, (0, -0.7, 1.35), "#2c3036", q, rot=(PI / 2, 0, 0))
    cyl("front", 0.5, 0.1, (0, -2.03, 1.35), "gold", q, rot=(PI / 2, 0, 0))
    cyl("funnel", 0.2, 0.9, (0, -1.5, 2.2), "#2c3036", q)
    for i in range(4):
        box("steam", (0.5 + i * 0.15,) * 3, (0.1 * i, -1.4 + i * 0.5, 2.9 + i * 0.35), "white", q, rot=(i, i, 0))
    box("cab", (1.5, 1.2, 1.9), (0, 1.1, 1.6), "#a3182b", q)
    box("roof", (1.7, 1.4, 0.14), (0, 1.1, 2.6), "#22252a", q)
    box("mail", (1.5, 3.8, 1.8), (0, 4.2, 1.5), "#2f5a7a", q)
    o = sign("MAIL", (-0.78, 3.6, 1.8), (PI / 2, 0, -PI / 2), 0.7, "white")
    o.parent = q


def pr_no_people(r):
    box("post", (0.16, 0.16, 2.2), (0, 0.05, 1.1), "#6b4326", r)
    box("board", (3.4, 0.12, 1.7), (0, 0, 2.7), "#2a4fa0", r)
    box("in", (3.2, 0.14, 1.5), (0, 0, 2.7), "white", r)
    for t, z in (("DO NOT POST", 2.98), ("CHILDREN", 2.42)):
        o = sign(t, (0, -0.1, z), (PI / 2, 0, 0), 0.42, "#2a4fa0")
        o.parent = r


def pr_spaghetti_tree(r):
    box("trunk", (0.45, 0.45, 2.4), (0, 0.3, 1.2), "#7a5636", r, grunge=0.6)
    for i in range(6):
        a = i * PI / 3
        box("branch", (1.5, 0.14, 0.14), (0.75 * math.cos(a), 0.3 + 0.75 * math.sin(a), 2.45), "#7a5636", r, rot=(0, 0, a))
    for x, y, z, w in ((0, 0.4, 3.2, 1.9), (-0.8, 0.3, 2.85, 1.3), (0.8, 0.4, 2.85, 1.3), (0, 0.3, 3.8, 1.2)):
        box("leaf", (w, w, 0.75), (x, y, z), rng.choice(["#5f9a45", "#78b04f"]), r, grunge=0.4)
    for i in range(46):
        a, d, h = rng.uniform(0, 2 * PI), rng.uniform(0.7, 1.45), rng.uniform(0.8, 1.5)
        box("spaghetti", (0.055, 0.055, h), (d * math.cos(a), 0.3 + d * math.sin(a), 2.5 - h / 2), "#ffe08a", r, emit=0.15)
    box("basket", (0.9, 0.7, 0.45), (1.35, -0.9, 0.23), "#b98a4a", r)
    for i in range(9):
        box("spaghetti", (0.05, 0.9, 0.05), (1.05 + i * 0.075, -0.9, 0.5), "#ffe08a", r, rot=(0.1, 0, rng.uniform(-0.3, 0.3)))


def pr_television(r):
    box("cabinet", (2.7, 1.2, 2.3), (0, 0.2, 1.75), "#7a4a26", r)
    for x in (-1.0, 1.0):
        box("leg", (0.14, 0.14, 0.7), (x, 0.2, 0.3), "#54301a", r)
        box("aerial", (0.05, 0.05, 1.2), (x * 0.35, 0.3, 3.4), "#c3cad3", r, rot=(0, x * 0.5, 0))
    box("screen", (1.75, 0.06, 1.45), (-0.3, -0.42, 1.9), "#c9d6dd", r, emit=0.7)
    box("suit", (0.8, 0.06, 0.5), (-0.3, -0.46, 1.42), "#3b3f45", r)
    box("face", (0.5, 0.06, 0.5), (-0.3, -0.47, 1.92), "#9aa4ad", r)
    box("hair", (0.54, 0.07, 0.14), (-0.3, -0.48, 2.2), "#22252a", r)
    for x in (-0.42, -0.18):
        box("eye", (0.07, 0.03, 0.09), (x, -0.51, 1.95), "black", r)
    for z in (2.4, 2.0):
        cyl("knob", 0.14, 0.1, (0.95, -0.45, z), "gold", r, rot=(PI / 2, 0, 0))
    for i in range(4):
        box("grille", (0.5, 0.04, 0.05), (0.95, -0.42, 1.65 - i * 0.13), "#3a2414", r)


def pr_spaghetti_tin(r):
    table(r)
    cyl("tin", 0.7, 1.4, (0, 0, 2.0), "#c3cad3", r)
    cyl("label", 0.72, 1.0, (0, 0, 2.0), "#c0272d", r)
    cyl("sauce", 0.62, 0.06, (0, 0, 2.7), "#d1401f", r)
    for i in range(12):
        box("spaghetti", (0.05, 0.05, 0.8), (rng.uniform(-0.35, 0.35), rng.uniform(-0.35, 0.35), 2.95), "#ffe08a", r,
            rot=(rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), 0))
    o = sign("SPAGHETTI", (0, -0.76, 2.0), (PI / 2, 0, 0), 0.25, "white")
    o.parent = r


def pr_telephones(r):
    for x, y in ((0, 0), (-1.5, 1.2), (1.5, 1.2)):
        q = empty("phone", (x, y, 0), r)
        box("plinth", (1.1, 1.0, 1.3), (0, 0, 0.65), "#6b4326", q)
        box("base", (0.8, 0.7, 0.3), (0, 0, 1.45), "#22252a", q)
        cyl("dial", 0.22, 0.05, (0, -0.37, 1.48), "white", q, rot=(PI / 2, 0, 0))
        box("neck", (0.3, 0.3, 0.25), (0, 0, 1.7), "#22252a", q)
        p = empty("receiver", (0, 0, 2.05), q)  # ringing, so it jumps
        p.rotation_euler = (0, 0.25, 0)
        box("bar", (1.1, 0.16, 0.14), (0, 0, 0), "#22252a", p)
        for e in (-0.5, 0.5):
            box("cup", (0.24, 0.26, 0.26), (e, 0, -0.1), "#22252a", p)
            box("ring", (0.08, 0.05, 0.4), (e * 1.7, 0, 0.35), "#ffd23a", p, rot=(0, e, 0), emit=1)


PROPS = {k[3:]: v for k, v in list(globals().items()) if k.startswith("pr_")}
PROPS["robot_open"] = lambda r: pr_robot(r, True)
PROP_ROOTS = {}
PROP_END = {}


def show_prop(name, f0, f1):
    """Put a prop on stage for these frames only. "text:18 DAYS" shows big letters."""
    r = PROP_ROOTS.get(name)
    if r is None:
        r = PROP_ROOTS[name] = empty("prop", (0, PROP_Y, 0))
        if name.startswith("text:"):
            for i, part in enumerate(name[5:].split("|")):
                o = sign(part, (0, 0, 3.0 - i * 1.15), (PI / 2, 0, 0), min(1.5, 6.4 / max(len(part), 1)), "#ffd23a")
                o.data.extrude = 0.14
                o.parent = r
        else:
            PROPS[name](r)
        PROP_END[name] = None
    keys = [(f0, 1.0), (f1, 0.0)]
    if PROP_END.get(name) != f0:  # not already showing in the shot before
        keys.insert(0, (f0 - 1, 0.0))
    for f, k in keys:
        r.scale = (k, k, k)
        r.keyframe_insert("scale", frame=f)
    PROP_END[name] = f1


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
    elif kind == "prop":  # slow push in on the thing being shown
        cs, ce = (1.7 * sd, PROP_Y - 7.6, 3.1), (1.1 * sd, PROP_Y - 6.3, 2.8)
        a_s = a_e = (0, PROP_Y, 1.0)
        lens = 34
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


OFF_STAGE = set()  # main characters hidden by the previous shot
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
    if CINEMA and shot.get("camera") == "prop":  # the cast would stand between the camera and the prop
        for c in chars.values():
            for f, k in ((f0 - 1, 1.0 if c.id not in OFF_STAGE else 0.0), (f0, 0.0), (f1 - 1, 0.0), (f1, 1.0)):
                if f >= 0:
                    c.root.scale = (k, k, k)
                    c.root.keyframe_insert("scale", frame=f)
        OFF_STAGE.update(chars)
    else:
        OFF_STAGE.clear()
    if shot.get("show"):
        show_prop(shot["show"], f0, f1)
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

for r in PROP_ROOTS.values():  # props cut in and out, they don't grow
    for fc in r.animation_data.action.fcurves:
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
