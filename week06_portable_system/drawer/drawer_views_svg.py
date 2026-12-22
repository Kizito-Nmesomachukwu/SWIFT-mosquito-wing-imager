#!/usr/bin/env python3
"""SWIFT electronics drawer: top view and handle-side view in one Inkscape SVG.

Geometry and cameras match the concept renders drawer_top_view.png and
drawer_handle_view.png (dimensions in mm).
Every face is projected with a pinhole camera, shaded with the same three
lights (hemisphere, sun, fill) and drawn back to front. Each view is one
Inkscape page and one layer; every part is a named group.

    python3 drawer_views_svg.py                  # writes swift_drawer_views.svg
    python3 drawer_views_svg.py my_name.svg
"""
import math
import sys

import numpy as np

W, H = 1600, 1100            # page size (px)
GAP = 100                    # gap between the two pages (px)
FOV = 30.0                   # vertical field of view (deg)
FPX = (H / 2) / math.tan(math.radians(FOV / 2))

VIEWS = [
    ("top", "Top view", (-40, 760, 430), (-10, 0, 25)),
    ("handle", "Handle view", (0, 540, 560), (0, -20, -10)),
]

# ---------------------------------------------------------------- dimensions
DW, DD, DH, T, F = 320, 240, 70, 5, 5                   # drawer outer size, wall, floor
GROUND_Y = -6
BB_X, BB_Z, BB_W, BB_L = 98, 2, 58, 170                 # breadboard
BB_TOP = F + 4 + 9.5
EX, EZ, EW, ED, EH, ET = -96, -62, 84, 56, 24, 3        # ESP32 enclosure
UX, UZ = -12, -58                                       # ULN2003
MX, MZ = -12, 8                                         # LED MOSFET module
PX, PZ = -86, 52                                        # Raspberry Pi bay
EXIT_X, EXIT_Z, RUN = DW / 2, -62, -101                 # cable exit, bundle line

# ---------------------------------------------------------------- colours and light
def lin(hexcol):
    c = np.array([(hexcol >> 16) & 255, (hexcol >> 8) & 255, hexcol & 255]) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


SKY, GROUND_COL = lin(0xDFE8FF), lin(0x30343C)
SUN_DIR, SUN_I = unit((-260, 620, 360)), 2.2
FILL_DIR, FILL_COL = unit((300, 300, -200)), 0.5 * lin(0xBFD0FF)
ACES_IN = np.array([[0.59719, 0.07600, 0.02840],
                    [0.35458, 0.90834, 0.13383],
                    [0.04823, 0.01566, 0.83777]]).T
ACES_OUT = np.array([[1.60475, -0.10208, -0.00327],
                     [-0.53108, 1.10813, -0.07276],
                     [-0.07367, -0.00605, 1.07602]]).T


def to_hex(c_lin):
    c = c_lin * 1.05 / 0.6                               # exposure, ACES filmic
    c = ACES_IN @ c
    c = (c * (c + 0.0245786) - 0.000090537) / (c * (0.983729 * c + 0.4329510) + 0.238081)
    c = np.clip(ACES_OUT @ c, 0, 1)
    s = np.where(c <= 0.0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - 0.055)
    r, g, b = (np.clip(np.round(s * 255), 0, 255)).astype(int)
    return f"#{r:02x}{g:02x}{b:02x}"


def shade(hexcol, n, metal=0.0, sun=True):
    n = unit(n)
    irr = 0.9 * (GROUND_COL + (SKY - GROUND_COL) * (0.5 * n[1] + 0.5))
    if sun:
        irr = irr + SUN_I * max(0.0, n @ SUN_DIR)
    irr = irr + FILL_COL * max(0.0, n @ FILL_DIR)
    albedo = lin(hexcol) * max(1.0 - metal, 0.45)
    return to_hex(albedo * irr / math.pi)


PLA, PLA_D, ENCL, HANDLE = 0x86867C, 0x707068, 0x7C7C74, 0x5E5E58
BRASS, ALU, CLIP = 0xC9A34A, 0x5D6470, 0x60605A

# ---------------------------------------------------------------- scene parts
class Part:
    """A named group: faces and strokes kept in the order they are added."""

    def __init__(self, name, stage):
        self.name, self.stage = name, stage
        self.items = []                     # ("face", verts, normal, col, metal, opacity) | ("line", pts, r, col, dash)
        self.floor_casters = []             # point sets that cast a shadow on the drawer floor

    def box(self, w, h, d, col, x, y, z, metal=0.0, opacity=1.0, cast=True):
        x0, x1, y0, y1, z0, z1 = x - w / 2, x + w / 2, y, y + h, z - d / 2, z + d / 2
        P = lambda a, b, c: (a, b, c)
        faces = [
            ([P(x0, y1, z0), P(x1, y1, z0), P(x1, y1, z1), P(x0, y1, z1)], (0, 1, 0)),
            ([P(x0, y0, z0), P(x1, y0, z0), P(x1, y0, z1), P(x0, y0, z1)], (0, -1, 0)),
            ([P(x0, y0, z1), P(x1, y0, z1), P(x1, y1, z1), P(x0, y1, z1)], (0, 0, 1)),
            ([P(x0, y0, z0), P(x1, y0, z0), P(x1, y1, z0), P(x0, y1, z0)], (0, 0, -1)),
            ([P(x1, y0, z0), P(x1, y0, z1), P(x1, y1, z1), P(x1, y1, z0)], (1, 0, 0)),
            ([P(x0, y0, z0), P(x0, y0, z1), P(x0, y1, z1), P(x0, y1, z0)], (-1, 0, 0)),
        ]
        for v, n in faces:
            self.items.append(("face", np.array(v, float), np.array(n, float), col, metal, opacity))
        if cast:
            corners = np.array([[a, b, c] for a in (x0, x1) for b in (y0, y1) for c in (z0, z1)], float)
            self.floor_casters.append(corners)

    def cyl(self, r, h, col, x, y, z, seg=16, metal=0.0, cast=True):
        a = np.linspace(0, 2 * math.pi, seg, endpoint=False)
        ring = np.stack([x + r * np.cos(a), np.zeros(seg), z + r * np.sin(a)], 1)
        lo, hi = ring + [0, y, 0], ring + [0, y + h, 0]
        for i in range(seg):
            j = (i + 1) % seg
            mid = (a[i] + a[j]) / 2
            self.items.append(("face", np.array([lo[i], lo[j], hi[j], hi[i]]),
                               np.array([math.cos(mid), 0, math.sin(mid)]), col, metal, 1.0))
        self.items.append(("face", hi, np.array([0, 1.0, 0]), col, metal, 1.0))
        if cast:
            self.floor_casters.append(np.vstack([lo, hi]))

    def line(self, pts, r, col, dash=None, cast=False):
        pts = np.asarray(pts, float)
        self.items.append(("line", pts, r, col, dash))
        if cast:
            self.floor_casters.append(("line", pts, r))

    def wire(self, ctrl, col, r=1.3, cast=True):
        self.line(catmull_rom(ctrl), r, col, cast=cast)


def catmull_rom(ctrl, n=40):
    """Centripetal Catmull-Rom through the control points (three.js CatmullRomCurve3)."""
    P = [np.array(p, float) for p in ctrl]
    P = [2 * P[0] - P[1]] + P + [2 * P[-1] - P[-2]]
    out = []
    for k in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[k - 1], P[k], P[k + 1], P[k + 2]
        d0, d1, d2 = (np.linalg.norm(p1 - p0) ** 0.5, np.linalg.norm(p2 - p1) ** 0.5,
                      np.linalg.norm(p3 - p2) ** 0.5)
        d1 = d1 if d1 > 1e-4 else 1.0
        d0 = d0 if d0 > 1e-4 else d1
        d2 = d2 if d2 > 1e-4 else d1
        t1 = ((p1 - p0) / d0 - (p2 - p0) / (d0 + d1) + (p2 - p1) / d1) * d1
        t2 = ((p2 - p1) / d1 - (p3 - p1) / (d1 + d2) + (p3 - p2) / d2) * d1
        c2, c3 = -3 * p1 + 3 * p2 - 2 * t1 - t2, 2 * p1 - 2 * p2 + t1 + t2
        for t in np.linspace(0, 1, n, endpoint=k == len(P) - 3):
            out.append(p1 + t1 * t + c2 * t * t + c3 * t ** 3)
    return np.array(out)


# stages, drawn in this order
FRAME, FLOOR, WALLS, PARTS, WIRES, TOP, FRONT = range(7)


def build_scene():
    parts = []

    def part(name, stage):
        p = Part(name, stage)
        parts.append(p)
        return p

    # aluminium frame above the drawer
    for s in (-1, 1):
        part("Frame rail " + ("left" if s < 0 else "right"), FRAME).box(16, 16, DD + 60, ALU, s * (DW / 2 + 30), DH + 8, -10, metal=0.5)
        part("Frame post " + ("left" if s < 0 else "right"), FRAME).box(16, 150, 16, ALU, s * (DW / 2 + 30), DH + 8, -DD / 2 - 40, metal=0.5)
    part("Frame cross beam", FRAME).box(DW + 76, 16, 16, ALU, 0, DH + 8, -DD / 2 - 40, metal=0.5)

    # outgoing cable outside the right wall
    part("Cable to camera tower", FRAME).wire(
        [(EXIT_X + 2, F + 30, EXIT_Z + 2), (EXIT_X + 24, F + 30, EXIT_Z + 4), (EXIT_X + 48, F + 10, EXIT_Z + 30),
         (EXIT_X + 64, F - 4, EXIT_Z + 70), (EXIT_X + 76, F - 4, EXIT_Z + 140)], 0x141414, 6.5, cast=False)

    # drawer body
    part("Drawer floor", FLOOR).box(DW, F, DD, PLA, 0, 0, 0)
    part("Back wall", WALLS).box(DW, DH, T, PLA, 0, 0, -DD / 2 + T / 2)
    part("Left wall", WALLS).box(T, DH, DD, PLA, -DW / 2 + T / 2, 0, 0)
    part("Right wall", WALLS).box(T, DH, DD, PLA, DW / 2 - T / 2, 0, 0)

    for i, (x, z) in enumerate([(-DW / 2 + 12, -DD / 2 + 12), (DW / 2 - 12, -DD / 2 + 12),
                                (-DW / 2 + 12, DD / 2 - 12), (DW / 2 - 12, DD / 2 - 12)]):
        p = part(f"Brass insert {i + 1}", PARTS)
        p.cyl(6, 10, PLA, x, F, z)
        p.cyl(3, 10.4, BRASS, x, F, z, metal=0.8, cast=False)

    # breadboard in its pocket
    p = part("Breadboard", PARTS)
    p.box(BB_W + 14, 6, BB_L + 14, PLA_D, BB_X, F, BB_Z)
    p.box(BB_W, 9.5, BB_L, 0xEEECE5, BB_X, F + 4, BB_Z)
    p.items.extend(breadboard_top())

    # ESP32 enclosure: walls the camera sees from inside come first, the rest after the board
    p = part("ESP32 enclosure", PARTS)
    p.box(EW, 3, ED, ENCL, EX, F, EZ)
    p.box(EW, EH, ET, ENCL, EX, F, EZ - ED / 2 + ET / 2)
    p.box(ET, EH, ED, ENCL, EX - EW / 2 + ET / 2, F, EZ)
    for dx, dz in [(-24, -10), (24, -10), (-24, 10), (24, 10)]:
        p.cyl(2.4, 6, BRASS, EX + dx, F + 3, EZ + dz, seg=12, metal=0.8, cast=False)
    p.box(55, 1.6, 28, 0x1C1C1C, EX, F + 9, EZ, cast=False)
    p.box(18, 3, 25, 0xC7C9CC, EX + 14, F + 10.6, EZ, metal=0.7, cast=False)
    p.box(6, 3, 5, 0x9A9A9A, EX - 27, F + 10.6, EZ, metal=0.6, cast=False)
    for s in (-1, 1):
        for i in range(19):
            p.box(2.2, 2.4, 2.2, 0xE8C21E, EX - 24 + i * 2.6, F + 10.6, EZ + s * 12.4, cast=False)
    p.box(ET, EH, ED, ENCL, EX + EW / 2 - ET / 2, F, EZ)
    p.box(EW, EH, ET, ENCL, EX, F, EZ + ED / 2 - ET / 2)
    for i in range(-2, 3):
        p.box(4, 10, 1, 0x2B2B2B, EX + i * 10, F + 8, EZ + ED / 2 + 0.2, cast=False)

    def standoffs(p, x, z):
        for dx, dz in [(-14, -12), (14, -12), (-14, 12), (14, 12)]:
            p.cyl(2, 5, BRASS, x + dx, F, z + dz, seg=10, metal=0.8, cast=False)

    p = part("ULN2003 motor driver", PARTS)
    standoffs(p, UX, UZ)
    p.box(35, 1.6, 32, 0x2D7A3A, UX, F + 5, UZ)
    p.box(10, 4, 19, 0x111111, UX - 6, F + 6.6, UZ)
    p.box(16, 6, 6, 0xF2F2F2, UX + 6, F + 6.6, UZ - 12)
    for i in range(4):
        p.cyl(1.6, 2, 0xFF3A2A, UX + 12, F + 6.6, UZ - 3 + i * 4, seg=10, cast=False)

    p = part("LED MOSFET module", PARTS)
    standoffs(p, MX, MZ)
    p.box(34, 1.6, 26, 0x2453A8, MX, F + 5, MZ)
    p.box(10, 8, 8, 0x111111, MX - 4, F + 6.6, MZ)
    for s in (-1, 1):
        p.box(9, 8, 10, 0x2F7FD8, MX + 12, F + 6.6, MZ + s * 6.5)

    p = part("Raspberry Pi bay", PARTS)
    y = F + 0.85
    p.line([(PX - 48, y, PZ - 33), (PX + 48, y, PZ - 33), (PX + 48, y, PZ + 33), (PX - 48, y, PZ + 33),
            (PX - 48, y, PZ - 33)], None, 0xFFD27A, dash=True)
    for dx, dz in [(-29, -24.5), (29, -24.5), (-29, 24.5), (29, 24.5)]:
        p.cyl(2.5, 6, BRASS, PX + dx, F, PZ + dz, seg=12, metal=0.8)
    p.box(85, 1.6, 56, 0x2F9A4F, PX, F + 6.2, PZ, opacity=0.35, cast=False)

    for i, x in enumerate((-12, 60, 118)):
        part(f"Cable clip {i + 1}", PARTS).box(14, 3, 14, CLIP, x, F, RUN)

    # wiring
    p = part("ESP32 to ULN2003 (IN1-IN4)", WIRES)
    for i, c in enumerate((0x2F6FD2, 0xE8C21E, 0xFF8A1E, 0x3FAE49)):
        p.wire([(EX + 24, F + 13, EZ - 6 + i * 3), (EX + 46, F + 14, EZ - 6 + i * 3),
                (UX - 24, F + 10, UZ - 6 + i * 3), (UX - 17, F + 8, UZ - 6 + i * 3)], c, 1.1)
    p = part("ESP32 to MOSFET", WIRES)
    p.wire([(EX + 20, F + 13, EZ + 14), (EX + 40, F + 12, EZ + 30), (MX - 30, F + 9, MZ - 4), (MX - 17, F + 8, MZ - 4)], 0xC0392B, 1.1)
    p.wire([(EX + 22, F + 13, EZ + 16), (EX + 42, F + 11, EZ + 34), (MX - 30, F + 8, MZ + 2), (MX - 17, F + 8, MZ + 2)], 0x202020, 1.1)
    p = part("ESP32 to breadboard", WIRES)
    for i, (c, dz) in enumerate([(0xD23A3A, -14), (0x202020, -8), (0x8E44AD, -2)]):
        p.wire([(EX + 26, F + 13, EZ + dz), (EX + 50, F + 16, EZ + dz - 20), (40, F + 16, -86 + i * 3),
                (BB_X - 22, BB_TOP + 6, -72 + i * 6), (BB_X - 22 + i * 4, BB_TOP + 0.5, -62 + i * 6)], c, 1.1)
    p = part("Breadboard jumpers", WIRES)
    for zj, c in ((-40, 0xFF8A1E), (-20, 0x2F6FD2)):
        p.wire([(BB_X - 10, BB_TOP + 0.5, zj), (BB_X - 2, BB_TOP + 5, zj), (BB_X + 8, BB_TOP + 0.5, zj)], c, 0.9, cast=False)
    p = part("Cable bundle to exit", WIRES)
    for i, c in enumerate((0x2F6FD2, 0xFF69B4, 0xE8C21E, 0xFF8A1E, 0xD23A3A)):
        p.wire([(UX + 2 + i * 2, F + 12, UZ - 15), (UX + 4, F + 8, RUN + 6), (20, F + 5, RUN - 2 + i * 1.4),
                (130, F + 5, RUN - 2 + i * 1.4), (144, F + 8, RUN + 10), (145, F + 16, EXIT_Z - 3 + i * 1.2),
                (EXIT_X + 2, F + 30, EXIT_Z - 3 + i * 1.2)], c, 1.0)
    for i, c in enumerate((0xD23A3A, 0x202020)):
        p.wire([(MX + 17, F + 10, MZ - 6 + i * 12), (MX + 26, F + 8, MZ - 20), (MX + 30, F + 6, RUN + 8),
                (40, F + 5, RUN + 5 + i * 1.4), (130, F + 5, RUN + 5 + i * 1.4), (146, F + 8, RUN + 14),
                (147, F + 16, EXIT_Z + 4 + i * 1.2), (EXIT_X + 2, F + 30, EXIT_Z + 4 + i * 1.2)], c, 1.0)
    for i, c in enumerate((0x8E44AD, 0x202020)):
        p.wire([(BB_X + 22, BB_TOP + 0.5, -40 + i * 6), (BB_X + 34, BB_TOP + 8, -46),
                (146, F + 18, EXIT_Z + 8 + i * 1.4), (EXIT_X + 2, F + 30, EXIT_Z + 8 + i * 1.4)], c, 1.0)

    # parts that sit on top of the wiring
    p = part("ESP32 clamp bar", TOP)
    p.box(10, 3, ED + 6, 0x5F5F58, EX - 2, F + EH, EZ, cast=False)
    for s in (-1, 1):
        p.cyl(3.2, 1.6, 0xB8BCC2, EX - 2, F + EH + 3, EZ + s * (ED / 2 - 1), metal=0.9, cast=False)
    for i, x in enumerate((-12, 60, 118)):
        a = np.linspace(0, math.pi, 20)
        part(f"Cable clip {i + 1} loop", TOP).line(np.stack([x + 5 * np.cos(a), F + 3 + 5 * np.sin(a), np.full(20, RUN)], 1), 1.4, CLIP)
    a = np.linspace(0, 2 * math.pi, 40)
    part("Cable exit grommet", FRAME).line(np.stack([np.full(40, EXIT_X), F + 30 + 9 * np.sin(a), EXIT_Z + 2 - 9 * np.cos(a)], 1), 3, 0x1A1A1A)

    # front panel and handle
    p = part("Front panel", FRONT)
    p.box(DW + 16, DH + 14, 8, PLA_D, 0, -2, DD / 2 + 4)
    p = part("Handle", FRONT)
    for s in (-1, 1):
        p.box(8, 8, 22, HANDLE, s * 51, 30, DD / 2 + 15, cast=False)
    p.box(110, 8, 8, HANDLE, 0, 30, DD / 2 + 26, cast=False)
    return parts


def breadboard_top():
    """The breadboard face as flat quads (same layout as the 290 x 850 px texture)."""
    y = BB_TOP + 0.02
    sx, sz = BB_W / 290, BB_L / 850
    up = np.array([0, 1.0, 0])

    def rect(cx, cy, w, h, col):
        x0, z0 = BB_X - BB_W / 2 + cx * sx, BB_Z - BB_L / 2 + cy * sz
        x1, z1 = x0 + w * sx, z0 + h * sz
        return ("face", np.array([(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]), up, col, 0.0, 1.0)

    items = [rect(0, 0, 290, 850, 0xF4F2EC), rect(140, 0, 10, 850, 0xDCD9D0)]
    for x in (22, 262):
        items += [rect(x - 12, 10, 3, 830, 0xD23A3A), rect(x + 12, 10, 3, 830, 0x2F6FD2)]
    for yy in range(20, 830, 16):
        for x in (16, 28, 252, 264, 52, 68, 84, 100, 116, 174, 190, 206, 222, 238):
            items.append(rect(x, yy, 5, 5, 0x4A4A4A))
    return items


# ---------------------------------------------------------------- projection
class Camera:
    def __init__(self, eye, target):
        self.eye = np.array(eye, float)
        f = unit(np.array(target, float) - self.eye)
        r = unit(np.cross(f, (0, 1, 0)))
        self.R = np.array([r, np.cross(r, f), f])

    def view(self, P):
        return (np.atleast_2d(P) - self.eye) @ self.R.T

    def screen(self, V):
        return np.stack([W / 2 + FPX * V[:, 0] / V[:, 2], H / 2 - FPX * V[:, 1] / V[:, 2]], 1)

    def project(self, P):
        return self.screen(self.view(P))

    def depth(self, P):
        return float(np.linalg.norm(np.mean(np.atleast_2d(P), 0) - self.eye))


def fmt(pts):
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)


def hull(pts):
    pts = sorted(set(map(tuple, np.round(pts, 3))))
    if len(pts) < 3:
        return pts
    cross = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return lo[:-1] + hi[:-1]


def onto_plane(P, y0):
    """Shadow of points on the plane y = y0, cast by the sun."""
    P = np.atleast_2d(P).copy()
    h = np.maximum(P[:, 1] - y0, 0)
    P[:, 0] -= SUN_DIR[0] * h / SUN_DIR[1]
    P[:, 2] -= SUN_DIR[2] * h / SUN_DIR[1]
    P[:, 1] = y0
    return P


def draw_items(cam, items, out, indent="      "):
    for it in items:
        if it[0] == "face":
            _, V, n, col, metal, op = it
            if n @ (cam.eye - V.mean(0)) <= 0:
                continue
            c = shade(col, n, metal)
            extra = f' fill-opacity="{op}"' if op < 1 else f' stroke="{c}" stroke-width="0.6" stroke-linejoin="round"'
            out.append(f'{indent}<polygon points="{fmt(cam.project(V))}" fill="{c}"{extra}/>')
        else:
            _, P, r, col, dash = it
            if dash:
                out.append(f'{indent}<polyline points="{fmt(cam.project(P))}" fill="none" stroke="{to_hex(lin(col) * 0.75)}" '
                           f'stroke-width="2" stroke-dasharray="10,8"/>')
                continue
            w = 2 * r * FPX / np.mean(cam.view(P)[:, 2])
            out.append(f'{indent}<polyline points="{fmt(cam.project(P))}" fill="none" stroke="{shade(col, (0, 1, 0))}" '
                       f'stroke-width="{w:.2f}" stroke-linecap="round" stroke-linejoin="round"/>')


def grid(cam, out):
    """Black ground with white grid lines every 25 mm (major) and 6.25 mm (minor)."""
    near = 12.0
    for step, width, alpha in ((6.25, 0.7, 0.07), (25.0, 1.5, 0.5)):
        out.append(f'    <g inkscape:label="Grid {step:g} mm" stroke="#ffffff" stroke-opacity="{alpha}" stroke-width="{width}">')
        ks = np.arange(-1200, 1200 + step / 2, step)
        for k in ks:
            if step < 25 and abs(k / 25 - round(k / 25)) < 1e-9:
                continue
            for a, b in (((k, GROUND_Y, -1200), (k, GROUND_Y, 1200)), ((-1200, GROUND_Y, k), (1200, GROUND_Y, k))):
                va, vb = cam.view(a)[0], cam.view(b)[0]
                if va[2] < near and vb[2] < near:
                    continue
                if va[2] < near or vb[2] < near:
                    t = (near - va[2]) / (vb[2] - va[2])
                    vc = va + t * (vb - va)
                    va, vb = (vc, vb) if va[2] < near else (va, vc)
                (x1, y1), (x2, y2) = cam.screen(np.array([va, vb]))
                if max(x1, x2) < 0 or min(x1, x2) > W or max(y1, y2) < 0 or min(y1, y2) > H:
                    continue
                out.append(f'      <line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>')
        out.append("    </g>")


def page(key, cam, parts, out):
    out.append(f'    <rect x="0" y="0" width="{W}" height="{H}" fill="#000000"/>')
    grid(cam, out)

    # shadow on the ground: drawer body, frame and outside cable
    out.append('    <g inkscape:label="Shadow on ground" opacity="0.55">')
    body = np.array([[x, y, z] for x in (-DW / 2 - 8, DW / 2 + 8) for y in (-2, DH + 12) for z in (-DD / 2, DD / 2 + 8)])
    shapes = [body] + [c for p in parts if p.stage == FRAME for c in p.floor_casters if not isinstance(c, tuple)]
    for s in shapes:
        out.append(f'      <polygon points="{fmt(cam.project(np.array(hull(onto_plane(s, GROUND_Y)))))}" fill="#000000"/>')
    cable = next(p for p in parts if p.name == "Cable to camera tower").items[0]
    P = onto_plane(cable[1], GROUND_Y)
    out.append(f'      <polyline points="{fmt(cam.project(P))}" fill="none" stroke="#000000" '
               f'stroke-width="{2 * cable[2] * FPX / np.mean(cam.view(P)[:, 2]):.2f}" stroke-linecap="round"/>')
    out.append("    </g>")

    by_stage = {s: [p for p in parts if p.stage == s] for s in range(7)}
    for s in by_stage:
        if s in (FRAME, PARTS, WIRES, TOP):
            by_stage[s].sort(key=lambda p: -cam.depth(np.vstack([it[1] for it in p.items])))

    def emit(p):
        out.append(f'    <g inkscape:label="{p.name}">')
        draw_items(cam, p.items, out)
        out.append("    </g>")

    for p in by_stage[FRAME] + by_stage[FLOOR]:
        emit(p)

    # sun shadows on the drawer floor, clipped to the inner floor
    floor_col = shade(PLA, (0, 1, 0), sun=False)
    clip = cam.project(np.array([(-DW / 2 + T, F, -DD / 2 + T), (DW / 2 - T, F, -DD / 2 + T),
                                 (DW / 2 - T, F, DD / 2), (-DW / 2 + T, F, DD / 2)]))
    out.append(f'    <clipPath id="floor-{key}"><polygon points="{fmt(clip)}"/></clipPath>')
    out.append(f'    <g inkscape:label="Shadow on floor" clip-path="url(#floor-{key})" fill="{floor_col}">')
    for p in parts:
        if p.stage in (FLOOR,):
            continue
        for c in p.floor_casters:
            if isinstance(c, tuple):
                P = onto_plane(c[1], F)
                w = 2 * c[2] * FPX / np.mean(cam.view(P)[:, 2])
                out.append(f'      <polyline points="{fmt(cam.project(P))}" fill="none" stroke="{floor_col}" '
                           f'stroke-width="{w:.2f}" stroke-linecap="round"/>')
            elif p.stage != FRAME:
                out.append(f'      <polygon points="{fmt(cam.project(np.array(hull(onto_plane(c, F)))))}"/>')
    out.append("    </g>")

    for s in (WALLS, PARTS, WIRES, TOP, FRONT):
        for p in by_stage[s]:
            emit(p)


def main(path="swift_drawer_views.svg"):
    parts = build_scene()
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<!-- SWIFT electronics drawer, concept views. Generated by drawer_views_svg.py -->',
           f'<svg xmlns="http://www.w3.org/2000/svg" '
           f'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
           f'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" '
           f'width="{W}px" height="{H}px" viewBox="0 0 {W} {H}">',
           '  <title>SWIFT electronics drawer</title>',
           '  <sodipodi:namedview id="namedview" pagecolor="#000000" bordercolor="#888888" inkscape:document-units="px">']
    for i, (_, label, _, _) in enumerate(VIEWS):
        out.append(f'    <inkscape:page id="page-{i + 1}" x="{i * (W + GAP)}" y="0" width="{W}" height="{H}" inkscape:label="{label}"/>')
    out.append("  </sodipodi:namedview>")
    out.append(f'  <defs><clipPath id="page-clip"><rect x="0" y="0" width="{W}" height="{H}"/></clipPath></defs>')
    for i, (key, label, eye, target) in enumerate(VIEWS):
        out.append(f'  <g id="layer-{key}" inkscape:groupmode="layer" inkscape:label="{label}" '
                   f'transform="translate({i * (W + GAP)},0)" clip-path="url(#page-clip)">')
        page(key, Camera(eye, target), parts, out)
        out.append("  </g>")
    out.append("</svg>")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    print("wrote", path)


if __name__ == "__main__":
    main(*sys.argv[1:2])
