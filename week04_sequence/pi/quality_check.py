"""Automatic quality check of every picture, run on the Pi right after the capture.

Three questions, each one number with a limit:

  sharp enough?   sharpness score: edge strength in the wing region after light
                  smoothing divided by edge strength after strong smoothing. Strong
                  smoothing removes the fine detail of a sharp picture, so the ratio
                  is high; a blurred picture has no fine detail left to lose, so the
                  ratio drops towards 1.
  exposed right?  background level (bright part of the picture, 95th percentile) and
                  share of clipped pixels (pure white, detail lost).
  light even?     after flat-field correction the background should be flat:
                  darkest / brightest of a 4 x 3 grid of background levels.

The sharpness limit is set from the simulated focus sweep (calibrate_qc.py) at
200 um defocus, where Week 3 accuracy started to drop. The exposure limits keep
the background bright (signal well above the noise) without clipping.
All checks run on 7.4 um pixels (the HQ camera picture binned 2 x 2).
"""
import numpy as np
from scipy.ndimage import gaussian_filter, sobel

LIMITS = {
    "sharp_min": 4.3,          # calibrate_qc.py: mean score at 200 um defocus (4.28)
    "bg_min": 0.65,            # darker: lower signal against the noise
    "bg_max": 0.92,            # brighter: close to clipping
    "clip_max": 0.002,         # at most 0.2 % pure white pixels
    "even_min": 0.90,          # after flat-field correction
    "flat_even_min": 0.70,     # raw flat frame before the run: worse cannot be corrected well
}


def bin2(img):
    """2 x 2 binning: the check runs on a quarter of the pixels (fast on the Pi)."""
    h, w = (img.shape[0] // 2) * 2, (img.shape[1] // 2) * 2
    return img[:h, :w].reshape(h // 2, 2, w // 2, 2).mean(axis=(1, 3))


def wing_region(img):
    """Bounding box of the dark (wing) pixels; None for an empty field."""
    bg = np.percentile(img, 95)
    dark = img < 0.85 * bg
    rows = np.where(dark.mean(axis=1) > 0.01)[0]
    cols = np.where(dark.mean(axis=0) > 0.01)[0]
    if rows.size < 10 or cols.size < 10:
        return None
    return img[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]


def _edge(f, sigma):
    g = gaussian_filter(f, sigma)
    return float((sobel(g, 0) ** 2 + sobel(g, 1) ** 2).mean())


def sharpness(img):
    """Fine-to-coarse edge ratio in the wing region (about 6 when sharp, 1 when fully blurred)."""
    f = wing_region(img)
    if f is None:
        return float("nan")
    return _edge(f, 0.7) / _edge(f, 2.0)


def background_level(img):
    return float(np.percentile(img, 95))


def clipped(img):
    return float((img >= 254.5 / 255).mean())


def evenness(img, grid=(3, 4)):
    """Darkest / brightest background level over a grid of cells."""
    h, w = img.shape
    cells = [np.percentile(img[i * h // grid[0]:(i + 1) * h // grid[0], j * w // grid[1]:(j + 1) * w // grid[1]], 95)
             for i in range(grid[0]) for j in range(grid[1])]
    return float(min(cells) / max(cells))


def flat_field(img, dark, flat):
    """Week 2 correction: (image - dark) / (flat - dark), scaled back to the flat level."""
    d = np.clip(flat - dark, 1e-3, None)
    return np.clip((img - dark) / d * np.mean(d), 0, 1)


def check(img, dark, flat, binning=1, limits=LIMITS):
    """Returns (passed, reasons, metrics) for one picture. binning=2 for the full HQ picture."""
    corr = flat_field(img, dark, flat)
    if binning == 2:
        img, corr = bin2(img), bin2(corr)
    m = {"sharp": sharpness(corr), "bg": background_level(img), "clip": clipped(img),
         "even": evenness(corr)}
    reasons = []
    if not (m["sharp"] >= limits["sharp_min"]):
        reasons.append("blur")
    if m["bg"] < limits["bg_min"]:
        reasons.append("dark")
    if m["bg"] > limits["bg_max"] or m["clip"] > limits["clip_max"]:
        reasons.append("bright")
    if m["even"] < limits["even_min"]:
        reasons.append("uneven")
    return not reasons, reasons, m


def check_flat(flat, limits=LIMITS):
    """Before the run: is the light good enough to start?"""
    m = {"bg": background_level(flat), "even": evenness(flat), "clip": clipped(flat)}
    ok = limits["bg_min"] <= m["bg"] <= limits["bg_max"] and m["even"] >= limits["flat_even_min"]
    return ok, m
