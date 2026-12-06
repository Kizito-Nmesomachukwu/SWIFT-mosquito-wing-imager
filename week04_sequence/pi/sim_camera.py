"""Simulated camera: renders the picture the Pi HQ camera would take of one field.

One field is 15 x 11 mm with one column of 2 wings (Week 2 and 3). The picture is
built from the same imager model as the degradation study (NA 0.06 objective,
defocus, photon and read noise) plus the faults the quality check has to catch:

  defocus_um   slide not lying flat (persistent for that slide)
  shake_um     tray still vibrating at the capture (motion blur along the tray)
  exposure     brightness factor (LED flicker, room light; 1 = correct)
  led_tilt     one side of the field darker (LED moved; 0 = even)

Rendered at 7.4 um per pixel (half the HQ sensor resolution) to keep it fast.
"""
import math

import numpy as np
from PIL import Image
from scipy.ndimage import uniform_filter1d, zoom

import imager_model as im
from make_synthetic import wing_image

PX_UM = 7.4                      # object pixel (HQ camera 3.7 um, binned 2 x 2)
FIELD_MM = (15.0, 11.0)
WING_MM = 3.0                    # wing length
NA = 0.06
FULL_WELL_E = 6000               # electrons at the background level (assumed)
READ_E = 3.0
BG_LEVEL = 0.82                  # background brightness at the set exposure (of full scale)
VIGNETTING = 0.12                # lens fall-off to the corners, fixed by flat-field correction


def _wing_tile(rng):
    """One synthetic wing, scaled to WING_MM and resampled to PX_UM."""
    patch, period = bool(rng.integers(2)), (36, 24)[rng.integers(2)]
    w = wing_image(patch, period, rng)                       # 1.8 mm field, 1.6 mm wing at 1 um
    scale = (WING_MM / 1.6) / PX_UM                           # um per source px -> px
    return zoom(w, scale, order=1)


def illumination(shape, led_tilt=0.0):
    """LED light over the field: lens vignetting plus an optional tilt (LED moved)."""
    h, w = shape
    y, x = np.mgrid[0:h, 0:w]
    xn, yn = (x - w / 2) / (w / 2), (y - h / 2) / (h / 2)
    return (1 - VIGNETTING * (xn ** 2 + yn ** 2) / 2) * (1 + led_tilt * xn)


class SimCamera:
    def __init__(self, seed=0):
        self.rng = np.random.default_rng(seed)
        self.shape = (int(FIELD_MM[1] * 1000 / PX_UM), int(FIELD_MM[0] * 1000 / PX_UM))
        self.exposure_us = 8000                               # set exposure (Week 3 settings)
        self.scene = None

    def load_field(self):
        """New field: transmission map with one column of 2 wings."""
        h, w = self.shape
        t = np.ones(self.shape, np.float32)
        for k, yc in enumerate((0.3, 0.72)):
            tile = _wing_tile(self.rng)
            ang = self.rng.uniform(-8, 8)
            tile = np.asarray(Image.fromarray(tile).rotate(ang, resample=Image.BILINEAR, fillcolor=float(tile[0, 0])))
            tile = tile / np.median(tile[:20])                    # background of the tile -> 1
            th, tw = tile.shape
            y0 = int(yc * h - th / 2 + self.rng.uniform(-20, 20))
            x0 = int(w / 2 - tw / 2 + self.rng.uniform(-60, 60))
            ys, xs = slice(max(y0, 0), min(y0 + th, h)), slice(max(x0, 0), min(x0 + tw, w))
            t[ys, xs] = np.minimum(t[ys, xs], tile[ys.start - y0:ys.stop - y0, xs.start - x0:xs.stop - x0])
        self.scene = t

    def dark(self):
        e = self.rng.normal(0, READ_E, self.shape)
        return np.clip(e / FULL_WELL_E * BG_LEVEL, 0, 1)

    def capture(self, defocus_um=0.0, shake_um=0.0, exposure=1.0, led_tilt=0.0, empty=False):
        """Picture of the current field (or of an empty field for the flat frame), 0..1."""
        t = np.ones(self.shape, np.float32) if empty else self.scene
        img = im.blur(t, PX_UM, NA, defocus_um) if (defocus_um or not empty) else t
        if shake_um > 0:                                      # smear along the tray (x)
            n = max(2, int(round(shake_um / PX_UM)))
            img = uniform_filter1d(img, n, axis=1, mode="nearest")
        gain = exposure * self.exposure_us / 8000
        light = illumination(self.shape, led_tilt) * BG_LEVEL * gain
        e = self.rng.poisson(np.clip(img * light, 0, None) * FULL_WELL_E / BG_LEVEL).astype(np.float32)
        e += self.rng.normal(0, READ_E, self.shape)
        img = np.clip(e / (FULL_WELL_E / BG_LEVEL), 0, 1)
        return np.round(img * 255) / 255                       # 8-bit like the saved image


def save_preview(img, path, scale=0.25):
    a = (np.clip(img, 0, 1) * 255).astype(np.uint8)
    Image.fromarray(a).resize((int(a.shape[1] * scale), int(a.shape[0] * scale)), Image.BILINEAR).save(path, quality=85)
