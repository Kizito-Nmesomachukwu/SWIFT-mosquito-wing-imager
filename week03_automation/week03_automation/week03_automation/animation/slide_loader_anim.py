"""Slide loader animation (team design, Nov 2026). Units: 1 BU = 1 cm.

Story: four slides are dropped into the tower and stack up. The blue carrier, driven by the
motor through gear and rack (visible through the cut-open side), pushes the bottom slide out
along two rails, stops it under the camera field by field with the LED on, and pushes it onto
the yellow platform. The three springs under the platform press down under the slide, the slide
is lifted off by hand, the springs rise, and the carrier fetches the next slide. No text.

Usage: python slide_loader_anim.py <frames_dir> <W> <H> <samples> [fps] [t | t0:t1]
"""
import math
import os
import sys
import time

import bpy
from mathutils import Vector

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
OUT, W, H, SPP = os.path.abspath(ARGS[0]), int(ARGS[1]), int(ARGS[2]), int(ARGS[3])
FPS = float(ARGS[4]) if len(ARGS) > 4 else 12.0
SINGLE = ARGS[5] if len(ARGS) > 5 else None
HERE = os.path.dirname(os.path.abspath(__file__))
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


# ------------------------------------------------------------------ materials
def srgb(h):
    h = h.lstrip("#"); c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


def mat(name, hexcol, metal=0.0, rough=0.5, alpha=1.0, emit=None, estr=0.0):
    m = bpy.data.materials.new(name)
    if not m.node_tree:
        m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*srgb(hexcol), 1)
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    b.inputs["Alpha"].default_value = alpha
    if emit:
        b.inputs["Emission Color"].default_value = (*srgb(emit), 1)
        b.inputs["Emission Strength"].default_value = estr
    return m


M = dict(
    body=mat("body", "#7b8088", rough=0.55), base=mat("base", "#4a4e55", rough=0.6),
    wall=mat("wall", "#8c9199", rough=0.5), inner=mat("inner", "#3a3d43", rough=0.7),
    cut=mat("cut", "#c8582a", rough=0.5), rail=mat("rail", "#5b6068", metal=0.4, rough=0.35),
    tray=mat("tray", "#3f87c9", rough=0.4), rack=mat("rack", "#d0782f", rough=0.45),
    gear=mat("gear", "#e3c53a", metal=0.3, rough=0.35), steel=mat("steel", "#cfd3d8", metal=1.0, rough=0.25),
    black=mat("black", "#1b1c1f", rough=0.35), out=mat("out", "#e3c53a", rough=0.5),
    white=mat("white", "#f2f2f0", rough=0.4), red=mat("red", "#d23b2b", emit="#ff3b2b", estr=4.0),
    switch=mat("switch", "#e07b28", rough=0.45), pcb=mat("pcb", "#1f6a3f", rough=0.45),
    glass=mat("glass", "#d9eef6", rough=0.08, alpha=0.32), edge=mat("edge", "#2a8c7a", rough=0.25),
    acrylic=mat("acrylic", "#eef6fa", rough=0.02, alpha=0.06), mark=mat("mark", "#2b2b2b", rough=0.5),
    spring=mat("spring", "#c9ccd1", metal=1.0, rough=0.25), skin=mat("skin", "#c99a7b", rough=0.6),
    glove=mat("glove", "#5b7fd6", rough=0.55),
)
led_mat = mat("led", "#fff6dc", emit="#fff6dc", estr=0.0)

beam_mat = bpy.data.materials.new("beam"); beam_mat.use_nodes = True
nt = beam_mat.node_tree
for n_ in list(nt.nodes):
    nt.nodes.remove(n_)
o_ = nt.nodes.new("ShaderNodeOutputMaterial"); mix = nt.nodes.new("ShaderNodeMixShader")
tr_ = nt.nodes.new("ShaderNodeBsdfTransparent"); em = nt.nodes.new("ShaderNodeEmission")
em.inputs["Color"].default_value = (*srgb("#fff3d0"), 1); em.inputs["Strength"].default_value = 0.0
mix.inputs["Fac"].default_value = 0.12
nt.links.new(tr_.outputs[0], mix.inputs[1]); nt.links.new(em.outputs[0], mix.inputs[2])
nt.links.new(mix.outputs[0], o_.inputs["Surface"])


def assign(o, m):
    o.data.materials.clear(); o.data.materials.append(m)


def box(sx, sy, sz, loc, m, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.scale = (sx, sy, sz); bpy.ops.object.transform_apply(scale=True)
    assign(o, m)
    if bevel:
        b = o.modifiers.new("b", "BEVEL"); b.width = bevel; b.segments = 2; b.limit_method = "ANGLE"
    return o


def boxr(x0, x1, y0, y1, z0, z1, m, bevel=0.0):
    return box(x1 - x0, y1 - y0, z1 - z0, ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), m, bevel)


def cyl(r, h, loc, m, rot=(0, 0, 0), verts=48):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=loc, rotation=rot, vertices=verts)
    o = bpy.context.object; assign(o, m); bpy.ops.object.shade_smooth(); return o


def parent(child, par):
    mw = child.matrix_world.copy(); child.parent = par; child.matrix_world = mw


def empty(name, loc=(0, 0, 0)):
    e = bpy.data.objects.new(name, None); e.location = loc; scene.collection.objects.link(e); return e


def helix(name, x, y, z0, z1, r=0.42, turns=6, wire=0.045):
    cu = bpy.data.curves.new(name, "CURVE"); cu.dimensions = "3D"; cu.bevel_depth = wire
    cu.bevel_resolution = 3
    sp = cu.splines.new("POLY"); n = turns * 24; sp.points.add(n - 1)
    for i in range(n):
        a = i / n * 2 * math.pi * turns
        sp.points[i].co = (r * math.cos(a), r * math.sin(a), (z1 - z0) * i / (n - 1), 1)
    o = bpy.data.objects.new(name, cu); scene.collection.objects.link(o)
    o.data.materials.append(M["spring"]); o.location = (x, y, z0)
    return o


# ------------------------------------------------------------------ layout (cm)
Z0 = 4.4                      # floor of the track channel
RP = Z0 + 0.6                 # rail plane: slides slide on the rails at this height
SL_T, SL_L, SL_W = 0.16, 7.5, 2.5
TOWER_X = -5.95               # stack centre
CAM_X = 1.0
PIN_X = -1.0
X_LEFT, X_RIGHT = -30.0, 14.0
GEAR_Y = -0.75                # gear and rack sit at the front so the cut-out shows them
GEAR_R = 1.0
RACK_Z1 = Z0 - 0.55           # top of the rack teeth line
GEAR_Z = RACK_Z1 - 0.12 - GEAR_R

# base plate and feet
boxr(X_LEFT - 1, X_RIGHT, -3.0, 3.0, 0.4, 0.8, M["base"], 0.1)
for fx in (X_LEFT, X_RIGHT - 1):
    for fy in (-2.6, 2.6):
        cyl(0.35, 0.4, (fx, fy, 0.2), M["black"])

# hollow body: back wall, channel floor (with a slot for the rack web), front wall with a cut-out
boxr(X_LEFT, X_RIGHT, 1.55, 1.85, 0.8, Z0, M["body"], 0.04)
boxr(X_LEFT, X_RIGHT, -1.85, GEAR_Y - 0.12, Z0 - 0.25, Z0, M["body"])
boxr(X_LEFT, X_RIGHT, GEAR_Y + 0.12, 1.85, Z0 - 0.25, Z0, M["body"])
boxr(X_LEFT, X_RIGHT, -1.55, 1.55, 0.8, 0.95, M["inner"])
CUT0, CUT1 = -11.0, 7.0
boxr(X_LEFT, CUT0, -1.85, -1.55, 0.8, Z0, M["body"], 0.04)
boxr(CUT1, X_RIGHT, -1.85, -1.55, 0.8, Z0, M["body"], 0.04)
boxr(CUT0, CUT1, -1.85, -1.55, 0.8, 1.05, M["body"])
# cut faces marked in orange, as in a section drawing
for xc in (CUT0, CUT1):
    boxr(xc - 0.03, xc + 0.03, -1.86, -1.54, 1.05, Z0, M["cut"])
boxr(CUT0, CUT1, -1.86, -1.54, 1.02, 1.08, M["cut"])
for s in (-1, 1):                                    # end caps
    xs = X_LEFT if s < 0 else X_RIGHT
    boxr(xs - 0.15 * (s < 0), xs + 0.15 * (s > 0), -1.85, 1.85, 0.8, Z0, M["body"])

# rails the slides slide on, and low track walls
for s in (-1, 1):
    boxr(-12.5, X_RIGHT, s * 1.0, s * 1.5, Z0, RP, M["rail"], 0.03)
    boxr(X_LEFT, X_RIGHT, s * 1.55, s * 1.85, Z0, RP + 0.25, M["wall"], 0.04)

# tower (magazine)
TZ1 = Z0 + 7.5
tx0, tx1 = TOWER_X - 3.95, TOWER_X + 3.95
boxr(tx0 - 0.3, tx0, -1.85, 1.85, RP + 0.12, TZ1, M["wall"], 0.04)        # pusher passes below
boxr(tx1, tx1 + 0.3, -1.85, 1.85, RP + SL_T + 0.03, TZ1, M["wall"], 0.04)  # one slide passes below
boxr(tx0, tx1, 1.55, 1.85, RP + 0.25, TZ1, M["wall"], 0.04)
boxr(tx0, tx1, -1.85, -1.55, RP + 1.8, TZ1, M["acrylic"])
boxr(tx0 - 0.3, tx1 + 0.3, 1.55, 1.85, TZ1, TZ1 + 0.25, M["wall"], 0.04)
boxr(tx0 - 0.3, tx0, -1.85, 1.85, TZ1, TZ1 + 0.25, M["wall"], 0.04)
boxr(tx1, tx1 + 0.3, -1.85, 1.85, TZ1, TZ1 + 0.25, M["wall"], 0.04)

# camera arm from the back, Pi HQ camera and lens
boxr(CAM_X - 0.7, CAM_X + 0.7, 2.0, 2.8, 0.8, Z0 + 5.6, M["body"], 0.05)
boxr(CAM_X - 0.8, CAM_X + 0.8, -1.2, 2.8, Z0 + 5.6, Z0 + 6.2, M["body"], 0.05)
boxr(CAM_X - 1.6, CAM_X + 1.6, -1.6, 1.6, Z0 + 4.2, Z0 + 5.6, M["black"], 0.12)
boxr(CAM_X - 1.9, CAM_X + 1.9, -1.9, 1.9, Z0 + 4.05, Z0 + 4.2, M["pcb"])
cyl(0.75, 0.9, (CAM_X, 0, Z0 + 3.6), M["black"])
cyl(0.6, 1.0, (CAM_X, 0, Z0 + 2.7), M["black"])
cyl(0.45, 0.05, (CAM_X, 0, Z0 + 2.18), M["glass"])

# LED on the channel floor under the camera, its board inside the body
led = cyl(0.42, 0.1, (CAM_X, 0.2, Z0 + 0.05), led_mat)
boxr(CAM_X - 1.0, CAM_X + 1.0, -0.2, 0.8, 2.2, Z0 - 0.25, M["white"], 0.03)
cyl(0.1, 0.06, (CAM_X + 0.5, -0.22, 3.0), M["red"], rot=(math.pi / 2, 0, 0), verts=16)
led_light = bpy.data.lights.new("ledl", "SPOT")
led_light.energy = 0.0; led_light.spot_size = math.radians(40); led_light.color = srgb("#fff3d0")
lo = bpy.data.objects.new("ledl", led_light); lo.location = (CAM_X, 0.2, Z0 + 0.12)
scene.collection.objects.link(lo); lo.rotation_euler = (math.pi, 0, 0)
bpy.ops.mesh.primitive_cone_add(vertices=48, radius1=0.7, radius2=0.5, depth=2.1, location=(CAM_X, 0.1, Z0 + 1.2))
beam = bpy.context.object; assign(beam, beam_mat)

# drive: gear inside the body (seen through the cut-out), shaft to the NEMA 17 at the back
gear = empty("gear", (PIN_X, GEAR_Y, GEAR_Z))
g = cyl(GEAR_R, 0.35, (PIN_X, GEAR_Y, GEAR_Z), M["gear"], rot=(math.pi / 2, 0, 0)); parent(g, gear)
N_TEETH = 14
for k in range(N_TEETH):
    a = 2 * math.pi * k / N_TEETH
    t_ = box(0.2, 0.35, 0.26, (PIN_X + 1.08 * math.cos(a), GEAR_Y, GEAR_Z + 1.08 * math.sin(a)), M["gear"])
    t_.rotation_euler = (0, -a, 0); parent(t_, gear)
for k in range(3):                                   # spokes so the turning is easy to see
    a = 2 * math.pi * k / 3
    s_ = box(1.3, 0.1, 0.16, (PIN_X + 0.4 * math.cos(a), GEAR_Y - 0.2, GEAR_Z + 0.4 * math.sin(a)), M["mark"])
    s_.rotation_euler = (0, -a, 0); parent(s_, gear)
cyl(0.14, 2.9, (PIN_X, GEAR_Y + 1.4, GEAR_Z), M["steel"], rot=(math.pi / 2, 0, 0))
cyl(0.35, 0.3, (PIN_X, 1.4, GEAR_Z), M["steel"], rot=(math.pi / 2, 0, 0))     # bearing in the back wall
MZ = GEAR_Z
boxr(PIN_X - 2.1, PIN_X + 2.1, 1.85, 6.05, MZ - 2.1, MZ + 2.1, M["black"], 0.2)
boxr(PIN_X - 2.1, PIN_X + 2.1, 1.85, 2.2, MZ - 2.1, MZ + 2.1, M["steel"], 0.1)
boxr(PIN_X - 2.1, PIN_X + 2.1, 5.7, 6.05, MZ - 2.1, MZ + 2.1, M["steel"], 0.1)

# limit switch at the home end of the rack, inside the cut-out
boxr(-10.6, -9.6, GEAR_Y - 0.35, GEAR_Y + 0.35, 1.05, 1.9, M["switch"], 0.04)

# ------------------------------------------------------------------ carrier (blue), rack (orange)
CAR_L = 8.2
LIP_HOME = TOWER_X - SL_L / 2 - 0.45            # lip just behind the bottom slide
carrier = empty("carrier")                        # built in carrier coordinates, lip at x = 0
parts = []
CZ0, CZ1 = Z0 + 0.18, RP - 0.05
parts.append(boxr(0, CAR_L, -0.95, -0.8, CZ0, CZ1, M["tray"]))
parts.append(boxr(0, CAR_L, 0.8, 0.95, CZ0, CZ1, M["tray"]))
for k in range(5):                                # four windows, one per camera field
    xr = 0.25 + k * SL_L / 4 + (0.0 if k else 0.1)
    parts.append(boxr(xr - 0.12, xr + 0.12, -0.8, 0.8, CZ0, CZ1, M["tray"]))
parts.append(boxr(0, CAR_L, GEAR_Y - 0.1, GEAR_Y + 0.1, Z0 - 0.3, CZ0, M["tray"]))   # web through the slot
RACK_X0, RACK_X1 = -20.0, CAR_L + 1.5
parts.append(boxr(RACK_X0, RACK_X1, GEAR_Y - 0.15, GEAR_Y + 0.15, RACK_Z1 + 0.05, Z0 - 0.3, M["rack"]))
pitch = 2 * math.pi * 1.08 / N_TEETH
x = RACK_X0 + 0.1
while x < RACK_X1 - 0.1:
    parts.append(boxr(x - 0.09, x + 0.09, GEAR_Y - 0.15, GEAR_Y + 0.15, RACK_Z1 - 0.2, RACK_Z1 + 0.05, M["rack"]))
    x += pitch
for p_ in parts:
    parent(p_, carrier)
# one-way pusher lip: stands up when pushing, folds down when the carrier returns under the stack
lip_pivot = empty("lip")
lp_ = boxr(-0.25, 0.0, -0.6, 0.6, CZ1 - 0.1, RP + 0.1, M["tray"]); parent(lp_, lip_pivot)
parent(lip_pivot, carrier)
lip_pivot.location = (0, 0, CZ1 - 0.1)
for c in lip_pivot.children:
    c.location.z -= CZ1 - 0.1
carrier.location.x = LIP_HOME

# ------------------------------------------------------------------ yellow output platform on springs
PX0, PX1 = 14.25, 22.6
plat = empty("platform")
pp = []
for s in (-1, 1):
    pp.append(boxr(PX0, PX1, s * 1.0, s * 1.6, RP - 0.3, RP, M["out"], 0.03))
pp.append(boxr(PX1, PX1 + 0.35, -1.6, 1.6, RP - 0.3, RP + 0.35, M["out"], 0.03))   # end stop
for s in (-1, 1):
    pp.append(boxr(PX0, PX1 + 0.35, s * 1.6, s * 1.75, RP - 0.3, RP + 0.25, M["out"], 0.03))
for p_ in pp:
    parent(p_, plat)
SPRING_Z0 = 0.55
SPRING_X = (15.4, 18.5, 21.6)
springs = []
for sx_ in SPRING_X:
    for sy_ in (-1.3, 1.3):
        cyl(0.55, 0.15, (sx_, sy_, SPRING_Z0 - 0.07), M["out"])          # foot
        springs.append(helix("spr", sx_, sy_, SPRING_Z0, RP - 0.3))
boxr(PX0 - 0.2, PX1 + 0.6, -2.0, 2.0, 0.25, 0.4, M["out"], 0.03)       # base frame on the floor
for xx in (PX0, PX1 + 0.3):
    for yy in (-1.85, 1.85):
        cyl(0.12, RP - 0.65, (xx, yy, (0.4 + RP - 0.25) / 2), M["steel"])   # guide posts

# ------------------------------------------------------------------ slides with eight wings
WING_IMG = {n: bpy.data.images.load(os.path.join(HERE, "textures", f"wing_{n}.png"))
            for n in ("amber", "teal", "magenta", "blue")}


def wing_material(name):
    m = bpy.data.materials.new(f"wing_{name}"); m.use_nodes = True
    t = m.node_tree; b = t.nodes["Principled BSDF"]
    tex = t.nodes.new("ShaderNodeTexImage"); tex.image = WING_IMG[name]
    t.links.new(tex.outputs["Color"], b.inputs["Base Color"])
    t.links.new(tex.outputs["Alpha"], b.inputs["Alpha"])
    b.inputs["Roughness"].default_value = 0.45
    return m


WING_M = {n: wing_material(n) for n in WING_IMG}
ORDERS = [["amber", "teal", "magenta", "blue"], ["blue", "amber", "teal", "magenta"],
          ["magenta", "blue", "amber", "teal"], ["teal", "magenta", "blue", "amber"]]


def make_slide(idx):
    s = empty(f"slide{idx}")
    g_ = box(SL_L - 0.08, SL_W - 0.08, SL_T, (0, 0, SL_T / 2), M["glass"]); parent(g_, s)
    for ex, ey, sx, sy in ((0, SL_W / 2 - 0.02, SL_L, 0.04), (0, -SL_W / 2 + 0.02, SL_L, 0.04),
                           (SL_L / 2 - 0.02, 0, 0.04, SL_W), (-SL_L / 2 + 0.02, 0, 0.04, SL_W)):
        e = box(sx, sy, SL_T - 0.035, (ex, ey, SL_T / 2), M["edge"]); parent(e, s)
    for col in range(4):
        name = ORDERS[idx % 4][col]
        for row, yy in enumerate((-0.5, 0.5)):
            bpy.ops.mesh.primitive_plane_add(size=1, location=(-2.8125 + col * 1.875 + (0.05 if row else -0.05),
                                                               yy, SL_T + 0.004))
            w = bpy.context.object
            w.scale = (1.45, 0.46, 1); w.rotation_euler = (0, 0, math.radians(6 if row else -6))
            assign(w, WING_M[name]); parent(w, s)
    return s


N_SL = 4
slides = [make_slide(i) for i in range(N_SL)]

# hand (gloved fingertips) that lifts the slides
hand = empty("hand")                              # gloved thumb and finger pinch the slide edges
for dy in (-1.45, 1.45):
    f = cyl(0.24, 1.9, (0.4, dy, 0.85), M["glove"], verts=24); parent(f, hand)
palm = box(2.2, 3.4, 0.7, (0.4, 0, 2.0), M["glove"], 0.3); parent(palm, hand)
wrist = cyl(0.8, 3.0, (0.4, -1.2, 3.3), M["glove"], rot=(math.radians(-35), 0, 0), verts=32); parent(wrist, hand)

# ------------------------------------------------------------------ studio: dark grid floor
grid_img = bpy.data.images.load(os.path.join(HERE, "textures", "grid.png"))
bpy.ops.mesh.primitive_plane_add(size=800, location=(0, 0, 0))
floor = bpy.context.object
fm = bpy.data.materials.new("floor"); fm.use_nodes = True
ft = fm.node_tree; fb = ft.nodes["Principled BSDF"]
tc_ = ft.nodes.new("ShaderNodeTexCoord"); mp = ft.nodes.new("ShaderNodeMapping")
mp.inputs["Scale"].default_value = (80, 80, 1)
tx_ = ft.nodes.new("ShaderNodeTexImage"); tx_.image = grid_img; tx_.interpolation = "Cubic"
ft.links.new(tc_.outputs["UV"], mp.inputs["Vector"]); ft.links.new(mp.outputs["Vector"], tx_.inputs["Vector"])
ft.links.new(tx_.outputs["Color"], fb.inputs["Base Color"])
fb.inputs["Roughness"].default_value = 0.8
assign(floor, fm)
world = bpy.data.worlds.new("w"); scene.world = world
world.node_tree.nodes["Background"].inputs[0].default_value = (*srgb("#1d1e21"), 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 1.0


def area(loc, size, power, target=(0, 0, 4)):
    L = bpy.data.lights.new("a", "AREA"); L.size = size; L.energy = power
    o = bpy.data.objects.new("a", L); o.location = loc; scene.collection.objects.link(o)
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


area((-25, -45, 60), 45, 120000); area((45, -25, 35), 30, 35000); area((0, 40, 40), 40, 30000)
area((0, -30, 4), 20, 9000, target=(0, 0, 2.5))          # low fill into the cut-out

cam = bpy.data.cameras.new("cam"); cam.lens = 40
co = bpy.data.objects.new("cam", cam); scene.collection.objects.link(co); scene.camera = co
target = empty("target")
tcn = co.constraints.new("TRACK_TO"); tcn.target = target
tcn.track_axis = "TRACK_NEGATIVE_Z"; tcn.up_axis = "UP_Y"

scene.render.engine = "CYCLES"; scene.cycles.device = "CPU"
scene.cycles.samples = SPP; scene.cycles.use_denoising = True
scene.cycles.max_bounces = 4; scene.cycles.transparent_max_bounces = 16
scene.cycles.use_adaptive_sampling = True; scene.cycles.adaptive_threshold = 0.03
scene.render.use_persistent_data = True
scene.render.resolution_x, scene.render.resolution_y = W, H
scene.view_settings.view_transform = "AgX"; scene.view_settings.look = "AgX - Medium High Contrast"
scene.view_settings.exposure = 0.2


# ------------------------------------------------------------------ timeline
def smooth(a):
    a = min(1.0, max(0.0, a)); return a * a * (3 - 2 * a)


def lerp(a, b, s):
    return a + (b - a) * s


FIELD = [2.8125, 0.9375, -0.9375, -2.8125]        # field centres on a slide, leading field first
PUSH = SL_L / 2 + 0.0                              # slide centre = lip + PUSH once in contact
DELIVER_LIP = PX0 - 0.05                           # slide fully on the platform
T_LOAD = [1.6, 3.0, 4.4, 5.8]
T_RUN = 7.6
segments = []      # (t0, t1, lip0, lip1)
captures = []      # times of image captures
cycle = []         # per slide: (t_push_start, t_arrive_platform, t_remove)
t, lip = T_RUN, LIP_HOME
for k in range(N_SL):
    t_start = t
    stops = [CAM_X - f - PUSH for f in FIELD]
    for s_ in stops:
        dur = 0.35 + 0.06 * abs(s_ - lip)
        segments.append((t, t + dur, lip, s_)); t += dur; lip = s_
        captures.append(t + 0.25); t += 0.85
    dur = 0.4 + 0.07 * abs(DELIVER_LIP - lip)
    segments.append((t, t + dur, lip, DELIVER_LIP)); t += dur; lip = DELIVER_LIP
    t_arrive = t
    t += 0.15
    dur = 0.5 + 0.06 * abs(LIP_HOME - lip)
    segments.append((t, t + dur, lip, LIP_HOME))
    t_back = t
    # the springs only take the slide's weight once the carrier is out from under it
    f_need = (DELIVER_LIP - (PX0 - CAR_L - 0.1)) / (DELIVER_LIP - LIP_HOME)
    xs = 0.0
    while smooth(xs) < f_need:
        xs += 0.001
    t_drop = t_back + xs * dur
    t += dur; lip = LIP_HOME
    t_remove = t_drop + 1.3
    cycle.append((t_start, t_arrive, t_remove, t_back, t_drop))
    t = max(t, t_remove + 1.6) + 0.2                  # next slide only after this one is off
T_IMG_END = captures[-1] + 0.6
T_END = cycle[-1][2] + 1.6 + 4.5


def lip_x(t):
    x_ = LIP_HOME
    for t0, t1, a, b in segments:
        if t >= t1:
            x_ = b
        elif t >= t0:
            return lerp(a, b, smooth((t - t0) / (t1 - t0)))
    return x_


def lip_fold(t):
    """1 = folded (returning under the stack), 0 = upright."""
    for t0, t1, a, b in segments:
        if t0 <= t <= t1 and b < a:
            return smooth((t - t0) / 0.15) * (1 - smooth((t - (t1 - 0.2)) / 0.2))
    return 0.0


def platform_drop(t):
    """Spring compression: down when a slide lands, up again when it is lifted off."""
    d = 0.0
    for _, _, tr, _, ta in cycle:
        if ta <= t:
            s = smooth((t - ta) / 0.35)
            wob = 0.12 * math.exp(-(t - ta) * 5) * math.sin((t - ta) * 18)
            up = smooth((t - (tr + 0.2)) / 0.35)
            d += (0.7 * s + wob * (1 - up)) * (1 - up)
    return d


def fall(t, t0, z_top, z_rest, x):
    if t < t0 - 0.9:
        return None
    if t < t0:
        s = smooth((t - (t0 - 0.9)) / 0.9)
        return (x, lerp(-6.0, 0.0, s), lerp(z_top + 4.0, z_top, s))
    dt = t - t0
    return (x, 0.0, max(z_rest, z_top - 0.5 * 245 * dt * dt))


def slide_pose(i, t):
    z_top = TZ1 + 0.4
    t_start, t_arr, t_rem, _, _ = cycle[i]
    # how many slides below this one have left the stack (each drop happens once it is clear)
    below = 0
    for j in range(i):
        tj = cycle[j][0]
        t_clear = next((t0 for t0, t1, a, b in segments if t0 >= tj and b + PUSH - SL_L / 2 > tx1 + 0.3), None)
        if t_clear is not None and t >= t_clear:
            below += smooth((t - t_clear) / 0.12)
    stack_z = RP + (i - below) * SL_T
    if t < t_start:
        if t < T_RUN:
            return fall(t, T_LOAD[i], z_top, RP + i * SL_T, TOWER_X), None
        return (TOWER_X, 0.0, stack_z), None
    lx = lip_x(t)
    if t < t_arr:
        return (max(TOWER_X, lx + PUSH), 0.0, RP), None
    x_ = DELIVER_LIP + PUSH
    z_ = RP - platform_drop(t)
    if t >= t_rem:                                   # lifted off by hand
        s = smooth((t - t_rem) / 1.3)
        if s >= 1.0:
            return None, None
        p = (x_ + 1.0 * s, -8.0 * s * s, z_ + 7.0 * smooth(min(1, (t - t_rem) / 0.7)))
        return p, p
    return (x_, 0.0, z_), None


def hand_pose(t):
    for i, (_, ta, tr, _, _) in enumerate(cycle):
        x_ = DELIVER_LIP + PUSH
        if tr - 0.8 <= t < tr:                       # reach in
            s = smooth((t - (tr - 0.8)) / 0.8)
            return (x_ + 1.0 * (1 - s), -8.0 * (1 - s), RP + 6.0 * (1 - s) + 0.1)
        if tr <= t < tr + 1.3:
            p, _ = slide_pose(i, t)
            if p:
                return (p[0], p[1], p[2] + 0.1)
    return None


def led_level(t):
    if t < T_RUN or t > T_IMG_END + 0.4:
        return 0.0
    level = smooth((t - T_RUN) / 0.6) * (1 - smooth((t - T_IMG_END) / 0.4))
    for tc in captures:
        if tc <= t <= tc + 0.3:
            level *= 1.0 + 1.2 * math.sin(math.pi * (t - tc) / 0.3)
    return level


C1, C2, C3, C4 = cycle
SHOTS = [
    (0.0, (24, -66, 50), (-2, 0, 5)),
    (1.6, (-3, -21, 15), (-6, 0, 6.6)),
    (T_RUN, (-3, -20, 13), (-6, 0, 6.0)),
    (C1[0] + 2.0, (1, -23, 9), (-1.5, 0, 4.0)),        # through the cut-out: gear and rack
    (C1[0] + 5.0, (3, -21, 13), (0, 0, 4.6)),
    (C1[1] - 0.6, (23, -24, 17), (18, 0, 3.6)),        # yellow platform and springs
    (C2[1] + 2.2, (23, -24, 17), (18, 0, 3.6)),
    (C3[0] + 1.0, (6, -50, 32), (3, 0, 4.5)),
    (C4[1] + 1.5, (12, -46, 26), (8, 0, 4.0)),
    (T_END, (24, -66, 50), (-2, 0, 5)),
]


def camera_at(t):
    for (t0, p0, q0), (t1, p1, q1) in zip(SHOTS, SHOTS[1:]):
        if t0 <= t <= t1:
            s = smooth((t - t0) / (t1 - t0))
            return [lerp(a, b, s) for a, b in zip(p0, p1)], [lerp(a, b, s) for a, b in zip(q0, q1)]
    return SHOTS[-1][1], SHOTS[-1][2]


def set_time(t):
    lx = lip_x(t)
    carrier.location.x = lx
    gear.rotation_euler = (0, (lx - LIP_HOME) / 1.08, 0)
    lip_pivot.rotation_euler = (0, math.radians(70) * lip_fold(t), 0)
    d = platform_drop(t)
    plat.location.z = -d
    for sp in springs:
        sp.scale.z = ((RP - 0.3 - d) - SPRING_Z0) / ((RP - 0.3) - SPRING_Z0)
    for i, s in enumerate(slides):
        p, _ = slide_pose(i, t)
        hide = p is None
        s.hide_render = hide
        for ch in s.children:
            ch.hide_render = hide
        if p:
            s.location = p
    hp = hand_pose(t)
    hand.hide_render = hp is None
    for ch in hand.children:
        ch.hide_render = hp is None
    if hp:
        hand.location = hp
    lv = led_level(t)
    led_mat.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 30.0 * lv
    led_light.energy = 60.0 * lv
    em.inputs["Strength"].default_value = 2.5 * lv
    beam.hide_render = lv < 0.01
    cp, ct = camera_at(t)
    co.location = cp; target.location = ct


if __name__ == "__main__":
    print(f"duration {T_END:.1f} s, imaging ends {T_IMG_END:.1f} s, cycles {[[round(x, 2) for x in c] for c in cycle]}")
    times = [k / FPS for k in range(int(T_END * FPS) + 1)]
    if SINGLE and ":" in SINGLE:
        a, b = map(float, SINGLE.split(":")); times = [t for t in times if a <= t <= b]
    elif SINGLE:
        times = [float(SINGLE)]
    for k, t in enumerate(times):
        fn = os.path.join(OUT, f"f{int(round(t * FPS)):04d}.png")
        if os.path.exists(fn) and not (SINGLE and ":" not in SINGLE):
            continue
        t_start = time.time()
        set_time(t)
        scene.render.filepath = fn
        bpy.ops.render.render(write_still=True)
        print(f"frame {k + 1}/{len(times)} t={t:.2f} {time.time() - t_start:.1f} s", flush=True)
