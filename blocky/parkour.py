"""First-person blocky parkour run (background footage for Reddit story Shorts). Runs inside Blender:

  xvfb-run -a blender -b -P blocky/parkour.py -- config.json out_frames_dir/ [--preview 1,200,400]

config: {"fps": 24, "res": [576, 1024], "duration": 75.0, "seed": 7}
Builds a course of floating pixel-textured blocks over water, then flies a first-person camera along it:
running along platforms and jumping the gaps, with a little head bob. Everything is generated, so we own it.
"""
import json
import math
import random
import sys

import bpy

ARGS = sys.argv[sys.argv.index("--") + 1:]
CFG = json.load(open(ARGS[0]))
OUT = ARGS[1].rstrip("/") + "/"
FPS = CFG.get("fps", 24)
RX, RY = CFG.get("res", [576, 1024])
DUR = float(CFG.get("duration", 60))
rng = random.Random(CFG.get("seed", 1))

THEMES = [  # (sky, water, [(top, side) block kinds])
    ("#8ccfff", "#2d7fd1", [("#62c04a", "#8a5a34"), ("#62c04a", "#8a5a34"), ("#5aa0e8", "#3f78c0"), ("#a9adb3", "#878b91")]),
    ("#ffc89a", "#3a6fb0", [("#e8d38a", "#cdb46a"), ("#62c04a", "#8a5a34"), ("#e07a4a", "#b85a32"), ("#f2f2f2", "#cfd4da")]),
    ("#b9a7ff", "#4a52c9", [("#9fe0ff", "#6fb6e0"), ("#f2f2f2", "#cfd4da"), ("#c48aff", "#9c62d8"), ("#62c04a", "#8a5a34")]),
    ("#9fe7d8", "#2aa198", [("#62c04a", "#8a5a34"), ("#f0c84a", "#c9a032"), ("#ff8fb0", "#d86a8c"), ("#a9adb3", "#878b91")]),
]
SKY, WATER, KINDS = THEMES[CFG.get("theme", rng.randrange(len(THEMES)))]


def hexcol(c):
    return tuple(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)) + (1,)


def _set(obj, attr, val):
    try:
        setattr(obj, attr, val)
    except (AttributeError, TypeError):
        pass


bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
    try:
        sc.render.engine = CFG.get("engine", eng)
        break
    except TypeError:
        pass
sc.render.resolution_x, sc.render.resolution_y = RX, RY
sc.render.fps = FPS
if sc.render.engine == "CYCLES":  # local testing only
    sc.cycles.samples = CFG.get("samples", 8)
_set(sc.eevee, "taa_render_samples", CFG.get("taa", 4))
_set(sc.eevee, "use_gtao", True)
_set(sc.eevee, "gtao_distance", 0.6)
_set(sc.eevee, "shadow_cascade_size", "2048")
_set(sc.eevee, "use_soft_shadows", False)
sc.view_settings.view_transform = "Standard"
_set(sc.view_settings, "look", "Medium High Contrast")
sc.render.image_settings.file_format = "PNG"
sc.render.filepath = OUT

w = bpy.data.worlds.new("w")
sc.world = w
w.use_nodes = True
_wn = w.node_tree
_bg = _wn.nodes["Background"]
_bg.inputs[0].default_value = hexcol(SKY)
_bg.inputs[1].default_value = 0.35  # soft ambient light; the camera still sees the full sky colour
_bg2 = _wn.nodes.new("ShaderNodeBackground")
_bg2.inputs[0].default_value = hexcol(SKY)
_bg2.inputs[1].default_value = 1.0
_lp = _wn.nodes.new("ShaderNodeLightPath")
_mx = _wn.nodes.new("ShaderNodeMixShader")
_wn.links.new(_lp.outputs["Is Camera Ray"], _mx.inputs[0])
_wn.links.new(_bg.outputs[0], _mx.inputs[1])
_wn.links.new(_bg2.outputs[0], _mx.inputs[2])
_wn.links.new(_mx.outputs[0], _wn.nodes["World Output"].inputs["Surface"])
# distance haze: mist pass is not available in EEVEE output, so fade far blocks toward the sky colour in the material


def block_mat(top, side, name):
    """Pixel-art block: top faces one colour, sides another, with per-pixel brightness noise; fades into the sky
    with distance from the camera."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value = 0.9
    _set(b.inputs.get("Specular IOR Level") or b.inputs.get("Specular"), "default_value", 0.1)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sep.inputs[0])
    gt = nt.nodes.new("ShaderNodeMath")
    gt.operation = "GREATER_THAN"
    gt.inputs[1].default_value = 0.5
    nt.links.new(sep.outputs["Z"], gt.inputs[0])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(gt.outputs[0], mix.inputs["Factor"])
    mix.inputs[6].default_value = hexcol(side)
    mix.inputs[7].default_value = hexcol(top)
    # 8x8 pixels per block face: floor(position*8) -> white noise -> brightness
    sc8 = nt.nodes.new("ShaderNodeVectorMath")
    sc8.operation = "SCALE"
    sc8.inputs["Scale"].default_value = 8.0
    nt.links.new(geo.outputs["Position"], sc8.inputs[0])
    fl = nt.nodes.new("ShaderNodeVectorMath")
    fl.operation = "FLOOR"
    nt.links.new(sc8.outputs[0], fl.inputs[0])
    wn = nt.nodes.new("ShaderNodeTexWhiteNoise")
    wn.noise_dimensions = "3D"
    nt.links.new(fl.outputs[0], wn.inputs["Vector"])
    rmp = nt.nodes.new("ShaderNodeMapRange")
    rmp.inputs["To Min"].default_value = 0.82
    rmp.inputs["To Max"].default_value = 1.06
    nt.links.new(wn.outputs["Value"], rmp.inputs["Value"])
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    nt.links.new(mix.outputs[2], mul.inputs[6])
    nt.links.new(rmp.outputs[0], mul.inputs[7])
    # edge darkening so blocks read as blocks: distance of the local position from the cell centre
    frac = nt.nodes.new("ShaderNodeVectorMath")
    frac.operation = "FRACTION"
    nt.links.new(geo.outputs["Position"], frac.inputs[0])
    sub = nt.nodes.new("ShaderNodeVectorMath")
    sub.operation = "SUBTRACT"
    sub.inputs[1].default_value = (0.5, 0.5, 0.5)
    nt.links.new(frac.outputs[0], sub.inputs[0])
    ab = nt.nodes.new("ShaderNodeVectorMath")
    ab.operation = "ABSOLUTE"
    nt.links.new(sub.outputs[0], ab.inputs[0])
    sp = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(ab.outputs[0], sp.inputs[0])
    mx1 = nt.nodes.new("ShaderNodeMath")
    mx1.operation = "MAXIMUM"
    nt.links.new(sp.outputs[0], mx1.inputs[0])
    nt.links.new(sp.outputs[1], mx1.inputs[1])
    mx2 = nt.nodes.new("ShaderNodeMath")
    mx2.operation = "MAXIMUM"
    nt.links.new(mx1.outputs[0], mx2.inputs[0])
    nt.links.new(sp.outputs[2], mx2.inputs[1])
    edge = nt.nodes.new("ShaderNodeMapRange")
    edge.inputs["From Min"].default_value = 0.44
    edge.inputs["From Max"].default_value = 0.5
    edge.inputs["To Min"].default_value = 1.0
    edge.inputs["To Max"].default_value = 0.72
    nt.links.new(mx2.outputs[0], edge.inputs["Value"])
    mul2 = nt.nodes.new("ShaderNodeMix")
    mul2.data_type = "RGBA"
    mul2.blend_type = "MULTIPLY"
    mul2.inputs["Factor"].default_value = 1.0
    nt.links.new(mul.outputs[2], mul2.inputs[6])
    nt.links.new(edge.outputs[0], mul2.inputs[7])
    # haze: mix toward the sky colour with camera distance
    cam_d = nt.nodes.new("ShaderNodeCameraData")
    hz = nt.nodes.new("ShaderNodeMapRange")
    hz.inputs["From Min"].default_value = 18.0
    hz.inputs["From Max"].default_value = 60.0
    hz.inputs["To Min"].default_value = 0.0
    hz.inputs["To Max"].default_value = 0.85
    nt.links.new(cam_d.outputs["View Z Depth"], hz.inputs["Value"])
    fog = nt.nodes.new("ShaderNodeMix")
    fog.data_type = "RGBA"
    nt.links.new(hz.outputs[0], fog.inputs["Factor"])
    nt.links.new(mul2.outputs[2], fog.inputs[6])
    fog.inputs[7].default_value = hexcol(SKY)
    nt.links.new(fog.outputs[2], b.inputs["Base Color"])
    em_key = "Emission Color" if "Emission Color" in b.inputs else "Emission"
    nt.links.new(fog.outputs[2], b.inputs[em_key])
    nt.links.new(hz.outputs[0], b.inputs["Emission Strength"])  # hazy blocks glow like the sky instead of shading
    return m


MATS = [block_mat(t, s, f"blk{i}") for i, (t, s) in enumerate(KINDS)]

_mesh = bpy.data.meshes.new("cube")
_mesh.from_pydata(
    [(x, y, z) for x in (-0.5, 0.5) for y in (-0.5, 0.5) for z in (-0.5, 0.5)],
    [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
_mesh.update()
_mesh.materials.append(None)


def block(x, y, z, kind, sx=1, sy=1, sz=1):
    """A cuboid made of sx*sy*sz unit blocks (one object; the pixel/edge texture tiles per unit in world space)."""
    o = bpy.data.objects.new("b", _mesh)
    sc.collection.objects.link(o)
    o.location = (x + (sx - 1) / 2, y + (sy - 1) / 2, z + (sz - 1) / 2)
    o.scale = (sx, sy, sz)
    o.material_slots[0].link = "OBJECT"
    o.material_slots[0].material = MATS[kind]
    return o


# ---------------------------------------------------------------- course
SPEED = 5.2      # units per second running
HOP_T = 0.62     # seconds in the air per jump
EYE = 1.62
DIRS = [(0, 1), (1, 0), (0, -1), (-1, 0)]

path = []        # list of (t, x, y, z) camera ground points (z = top surface height)
segments = []    # (start_xy, end_xy, z, dir)
t = 0.0
x, y, z = 0, 0, 0
d = 0
main_kind = 0
occupied = set()
while t < DUR + 3:
    dx, dy = DIRS[d]
    shape = rng.random()
    if shape < 0.35:
        n = 1
    elif shape < 0.75:
        n = rng.randint(2, 4)
    else:
        n = rng.randint(5, 8)
    width = 1 if n > 1 and rng.random() < 0.6 else rng.choice((1, 2))
    kind = main_kind if rng.random() < 0.65 else rng.randrange(len(KINDS))
    # platform cells from (x, y) forward n cells
    cells = [(x + dx * i, y + dy * i) for i in range(n)]
    for cx, cy in cells:
        for wv in range(width):
            px, py = (cx + wv * abs(dy), cy + wv * abs(dx))
            if (px, py, z) not in occupied:
                depth = 1 if rng.random() < 0.7 else rng.randint(2, 4)
                block(px, py, z - depth, kind, 1, 1, depth)
                occupied.add((px, py, z))
    off = (width - 1) / 2
    start = (x + off * abs(dy), y + off * abs(dx))
    end = (cells[-1][0] + off * abs(dy), cells[-1][1] + off * abs(dx))
    run_len = max(n - 1, 0) + 0.4
    path.append((t, start[0] - dx * 0.2, start[1] - dy * 0.2, z))
    t += run_len / SPEED
    path.append((t, end[0] + dx * 0.2, end[1] + dy * 0.2, z))
    # jump to the next platform: gap 1-3 cells, height change -1..+1, sometimes turn
    if rng.random() < 0.14:
        d = (d + rng.choice((1, 3))) % 4
        dx, dy = DIRS[d]
        gap = rng.randint(2, 3)
        x, y = int(end[0]) + dx * gap, int(end[1]) + dy * gap
    else:
        gap = rng.choice((2, 2, 3, 3, 4))
        side = rng.choice((0, 0, 0, 1, -1))
        x = int(round(end[0])) + dx * gap + side * abs(dy)
        y = int(round(end[1])) + dy * gap + side * abs(dx)
    z = max(-3, min(6, z + rng.choice((0, 0, 1, 1, -1))))
    t += HOP_T
    if rng.random() < 0.08:
        main_kind = rng.randrange(len(KINDS))

# scenery: floating blocks and tall pillars rising from the water around the course
xs = [p[1] for p in path]
ys = [p[2] for p in path]
for _ in range(int(len(path) * 2.2)):
    i = rng.randrange(len(path))
    _, px, py, pz = path[i]
    ang = rng.uniform(0, 2 * math.pi)
    r = rng.uniform(4.5, 16)
    bx, by = int(px + math.cos(ang) * r), int(py + math.sin(ang) * r)
    if any(abs(bx - qx) < 2.5 and abs(by - qy) < 2.5 for _, qx, qy, _ in path[max(0, i - 8):i + 8]):
        continue
    kind = rng.randrange(len(KINDS))
    if rng.random() < 0.5:
        h = rng.randint(6, 22)
        sx, sy = rng.choice(((1, 1), (2, 2), (3, 2), (2, 3), (3, 3)))
        block(bx, by, -12, kind, sx, sy, h)
    else:
        block(bx, by, int(pz + rng.randint(-4, 5)), kind, rng.randint(1, 3), rng.randint(1, 3), 1)

water = bpy.data.objects.new("water", bpy.data.meshes.new("wm"))
water.data.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
sc.collection.objects.link(water)
water.location = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, -11)
water.scale = (max(xs) - min(xs) + 200, max(ys) - min(ys) + 200, 1)
wm = bpy.data.materials.new("water")
wm.use_nodes = True
wb = wm.node_tree.nodes["Principled BSDF"]
wb.inputs["Base Color"].default_value = hexcol(WATER)
wb.inputs["Roughness"].default_value = 0.35
water.data.materials.append(wm)

bpy.ops.object.light_add(type="SUN", rotation=(0.7, 0.15, 0.9))
sun = bpy.context.object
sun.data.energy = 3.2
sun.data.angle = 0.05
bpy.ops.object.light_add(type="SUN", rotation=(2.4, 0.0, -2.0))
fill = bpy.context.object
fill.data.energy = 0.8
_set(fill.data, "use_shadow", False)

# ---------------------------------------------------------------- camera
cam_data = bpy.data.cameras.new("cam")
cam_data.lens = 18
cam_data.sensor_fit = "VERTICAL"
cam_data.sensor_height = 36
cam_data.clip_end = 400
cam = bpy.data.objects.new("cam", cam_data)
sc.collection.objects.link(cam)
sc.camera = cam
cam.rotation_mode = "XYZ"


# mark which path intervals are jumps (every second interval starting at index 1)
jump_iv = {i for i in range(1, len(path) - 1, 2)}


def cam_at(tt):
    for i, ((t0, x0, y0, z0), (t1, x1, y1, z1)) in enumerate(zip(path, path[1:])):
        if t0 <= tt <= t1:
            u = (tt - t0) / max(t1 - t0, 1e-6)
            px, py = x0 + (x1 - x0) * u, y0 + (y1 - y0) * u
            if i in jump_iv:
                pz = z0 + (z1 - z0) * u + 1.25 * 4 * u * (1 - u) + EYE
            else:
                pz = z0 + EYE + 0.06 * math.sin(tt * 2 * math.pi * 2.6)  # running bob
            return px, py, pz
    t0, x0, y0, z0 = path[-1]
    return x0, y0, z0 + EYE


frames = int(round(DUR * FPS)) + 1
yaw_prev = None
for f in range(1, frames + 1):
    tt = (f - 1) / FPS + 0.3
    cx, cy, cz = cam_at(tt)
    ax, ay, az = cam_at(tt + 0.55)
    yaw = math.atan2(ay - cy, ax - cx) - math.pi / 2
    if yaw_prev is not None:  # unwrap + smooth turns
        while yaw - yaw_prev > math.pi:
            yaw -= 2 * math.pi
        while yaw - yaw_prev < -math.pi:
            yaw += 2 * math.pi
        yaw = yaw_prev + (yaw - yaw_prev) * 0.22
    yaw_prev = yaw
    # look down at the landing spot: steeper while in the air
    bx, by, bz = cam_at(tt + 0.9)
    gz = bz - EYE
    pitch = math.atan2(gz - cz, max(math.hypot(bx - cx, by - cy), 0.5))
    pitch = max(-0.75, min(-0.2, pitch))
    cam.location = (cx, cy, cz)
    cam.rotation_euler = (math.pi / 2 + pitch, 0.0, yaw)
    cam.keyframe_insert("location", frame=f)
    cam.keyframe_insert("rotation_euler", frame=f)

sc.frame_start = 1
sc.frame_end = frames
print(f"PARKOUR: {len(path)} path points, {len(bpy.data.objects)} objects, {frames} frames", flush=True)
if "--preview" in ARGS:
    for fr in [int(v) for v in ARGS[ARGS.index("--preview") + 1].split(",")]:
        sc.frame_set(fr)
        sc.render.filepath = f"{OUT}preview_{fr:04d}.png"
        bpy.ops.render.render(write_still=True)
else:
    bpy.ops.render.render(animation=True)
