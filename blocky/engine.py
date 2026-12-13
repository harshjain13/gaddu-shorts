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


def mat(color, rough=0.6, emit=0.0):
    key = (color, rough, emit)
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(f"m{len(_mats)}")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = hexcol(color)
    b.inputs["Roughness"].default_value = rough
    if emit:
        b.inputs["Emission Color"].default_value = hexcol(color)
        b.inputs["Emission Strength"].default_value = emit
    _mats[key] = m
    return m


def box(name, size, loc, color, parent=None, rough=0.6, emit=0.0, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.object
    o.name = name
    o.scale = size
    if parent is not None:
        o.parent = parent
    o.location = loc
    o.rotation_euler = rot
    o.data.materials.append(mat(color, rough, emit))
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
        c.facing = 0.0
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
    else:  # unknown -> idle
        act(c, "idle", f0, f1)
        return
    c.k(c.root, "loc", f1 - 1, (c.pos[0], c.pos[1], c.root.location[2] if action in ("fly", "launch", "fall", "faint", "sit") else 0))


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
    x = (i - (n - 1) / 2) * 1.9
    chars[spec["id"]] = Char(spec, (x, 0.0), facing=0.0)
extras = []
spots = EXTRA_SPOTS[:]
rng.shuffle(spots)
shirts = ["red", "blue", "green", "orange", "purple", "teal", "white", "grey", "pink", "yellow", "black"]
skins = ["skin_yellow", "skin_light", "skin_tan", "skin_brown"]
hats = ["none", "none", "none", "cap", "hardhat", "none"]
for j in range(min(int(SB.get("extras", 4)), len(spots), 8)):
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

total_frames = 1
for shot in SB["shots"]:
    f0 = int(round(shot["start"] * FPS)) + 1
    f1 = int(round(shot["end"] * FPS)) + 1
    total_frames = max(total_frames, f1)
    acted = set()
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
    if ob.animation_data and ob.animation_data.action:
        for fc in ob.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"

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
