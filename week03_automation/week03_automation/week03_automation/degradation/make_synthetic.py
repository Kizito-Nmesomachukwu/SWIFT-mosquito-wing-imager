"""Synthetic wing images for testing the degradation pipeline without the real dataset.

Four classes built from two features:
  - a dark scale patch near the wing tip (coarse, survives strong blur): present or not
  - period of the dark scale spots along the veins (fine): 36 um or 24 um
so A = (no patch, 36 um), B = (patch, 36 um), C = (no patch, 24 um), D = (patch, 24 um).
Images are grayscale transmission maps at 1 um per pixel, 1.8 mm field of view.

    python make_synthetic.py out_dir 50
"""
import csv
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

PX_UM = 1.0
FOV_UM = 1800
CLASSES = {"A": (False, 36), "B": (True, 36), "C": (False, 24), "D": (True, 24)}


def wing_image(patch, period_um, rng):
    n = int(FOV_UM / PX_UM)
    img = Image.new("L", (n, n), int(255 * rng.uniform(0.86, 0.92)))
    d = ImageDraw.Draw(img)
    length = 1600 * rng.uniform(0.95, 1.05) / PX_UM
    width = length * rng.uniform(0.27, 0.31)
    ang = math.radians(rng.uniform(-10, 10))
    cx, cy = n / 2 + rng.uniform(-30, 30), n / 2 + rng.uniform(-30, 30)

    def P(u, v):                       # wing coordinates (u along, v across, in px) to image
        x, y = u - length / 2, v
        return (cx + x * math.cos(ang) - y * math.sin(ang), cy + x * math.sin(ang) + y * math.cos(ang))

    def half(t):                       # half width of the membrane: narrow base, rounded tip
        return width / 2 * math.sin(math.pi * min(1, t * 1.15)) ** 0.6 * (0.35 + 0.65 * t)

    outline = [(k / 119 * length, half(k / 119)) for k in range(120)]
    poly = [P(u, v) for u, v in outline] + [P(u, -v) for u, v in reversed(outline)]
    d.polygon(poly, fill=int(255 * rng.uniform(0.66, 0.74)))
    if patch:                          # dark patch of scales near the tip
        pu = rng.uniform(0.68, 0.76) * length
        patch_poly = [P(pu + 0.09 * length * math.cos(a), 0.3 * width * math.sin(a))
                      for a in np.linspace(0, 2 * math.pi, 40)]
        d.polygon(patch_poly, fill=int(255 * rng.uniform(0.40, 0.46)))

    # longitudinal veins, gently curved
    veins = []
    for v0 in (-0.42, -0.25, -0.08, 0.08, 0.25, 0.42):
        bend = rng.uniform(-0.03, 0.03)
        # veins follow the outline so they stay inside the membrane
        pts = [(t * length, (v0 + bend * math.sin(math.pi * t)) * 2 * half(t) * 0.92)
               for t in np.linspace(0.06, 0.93, 60)]
        veins.append(pts)
        d.line([P(*p) for p in pts], fill=60, width=int(12 / PX_UM))
    # crossvein linking the middle veins
    u = 0.5 * length
    i = 30
    d.line([P(u, veins[1][i][1]), P(u, veins[4][i][1])], fill=60, width=int(12 / PX_UM))

    # dark scale spots along every vein, spaced by the class period
    r = period_um / 4 / PX_UM
    for pts in veins:
        s = rng.uniform(0, period_um)
        seg = np.cumsum([0] + [math.dist(pts[j], pts[j + 1]) for j in range(len(pts) - 1)])
        for along in np.arange(s, seg[-1], period_um / PX_UM):
            j = min(np.searchsorted(seg, along) - 1, len(pts) - 2)
            f = (along - seg[j]) / (seg[j + 1] - seg[j])
            uu = pts[j][0] + f * (pts[j + 1][0] - pts[j][0])
            for side in (-1, 1):
                vv = pts[j][1] + f * (pts[j + 1][1] - pts[j][1]) + side * 2.2 * r
                x, y = P(uu, vv)
                d.ellipse([x - r, y - r, x + r, y + r], fill=35)
    img = img.filter(ImageFilter.GaussianBlur(0.7))
    return np.asarray(img, dtype=np.float32) / 255


def main(out_dir, per_class):
    rng = np.random.default_rng(1)
    rows = []
    for name, (patch, period) in CLASSES.items():
        os.makedirs(os.path.join(out_dir, name), exist_ok=True)
        for k in range(per_class):
            fn = os.path.join(name, f"{name}_{k:03d}.png")
            Image.fromarray((wing_image(patch, period, rng) * 255).astype(np.uint8)).save(os.path.join(out_dir, fn))
            rows.append([fn, name, PX_UM])
    with open(os.path.join(out_dir, "index.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["file", "label", "px_um"]); w.writerows(rows)
    print(f"{len(rows)} images in {out_dir}")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 50)
