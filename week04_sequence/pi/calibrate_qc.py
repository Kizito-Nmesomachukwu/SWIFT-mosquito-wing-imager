"""Set the quality-check limits from simulated pictures with known faults.

For 12 fields of 2 wings: focus error 0 to 400 um, tray shake 0 to 80 um,
brightness 0.5 to 1.4 times the set exposure and an LED tilt after calibration.
Writes calibration.csv and qc_calibration.png.

    python calibrate_qc.py ../results
"""
import csv
import os
import sys

import matplotlib.pyplot as plt
import numpy as np

import quality_check as qc
from sim_camera import SimCamera

plt.rcParams.update({"font.size": 9.5, "axes.labelsize": 10, "axes.titlesize": 10.5, "legend.fontsize": 9})

FOCUS = [0, 50, 100, 150, 200, 250, 300, 400]
SHAKE = [0, 15, 30, 45, 60, 80]
EXPOSURE = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4]
TILT = [0, 0.05, 0.1, 0.2]
# Week 3, clean-trained classifier on real wings (results_real)
W3_FOCUS = [0, 50, 100, 200, 400]
W3_ACC = [0.983, 0.983, 0.983, 0.940, 0.863]


def main(out):
    os.makedirs(out, exist_ok=True)
    cam = SimCamera(seed=11)
    dark, flat = cam.dark(), cam.capture(empty=True)
    rows = []
    for k in range(12):
        cam.load_field()
        cases = ([("focus_um", v, dict(defocus_um=v)) for v in FOCUS] +
                 [("shake_um", v, dict(shake_um=v)) for v in SHAKE] +
                 [("exposure", v, dict(exposure=v)) for v in EXPOSURE] +
                 [("led_tilt", v, dict(led_tilt=v)) for v in TILT])
        for name, v, kw in cases:
            ok, why, m = qc.check(cam.capture(**kw), dark, flat)
            rows.append(dict(field=k, fault=name, value=v, passed=int(ok), reasons="+".join(why),
                             **{key: round(val, 4) for key, val in m.items()}))
        print(f"field {k + 1}/12 done")
    with open(os.path.join(out, "calibration.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    plot(rows, os.path.join(out, "qc_calibration.png"))
    for name, vals in (("focus_um", FOCUS), ("shake_um", SHAKE), ("exposure", EXPOSURE), ("led_tilt", TILT)):
        print(name, " ".join(f"{v}:{np.mean([r['passed'] for r in rows if r['fault'] == name and r['value'] == v]):.2f}"
                             for v in vals))


def stats(rows, fault, vals, key):
    a = [[r[key] for r in rows if r["fault"] == fault and r["value"] == v] for v in vals]
    return np.array([np.mean(x) for x in a]), np.array([np.std(x) for x in a])


def plot(rows, path):
    L = qc.LIMITS
    fig, ax = plt.subplots(1, 3, figsize=(7.4, 2.9), dpi=300)
    c, band, lim = "#2f4f7f", "#c9d6ea", "#c0392b"
    for a, fault, vals, xl, title in ((ax[0], "focus_um", FOCUS, "focus error (µm)", "out of focus"),
                                      (ax[1], "shake_um", SHAKE, "tray shake (µm)", "tray still moving")):
        m, s = stats(rows, fault, vals, "sharp")
        a.fill_between(vals, m - s, m + s, color=band, lw=0)
        a.plot(vals, m, "o-", color=c, lw=1.8, ms=4, label="sharpness score")
        a.axhline(L["sharp_min"], color=lim, ls="--", lw=1.5, label="limit")
        a.set_xlabel(xl); a.set_title(title); a.set_ylim(1, 8)
    ax[0].set_ylabel("sharpness score")
    t = ax[0].twinx()
    t.plot(W3_FOCUS, W3_ACC, "s:", color="#888", ms=4, lw=1.4, label="Week 3 accuracy")
    t.set_ylim(0.6, 1.02); t.set_ylabel("Week 3 accuracy", color="#666")
    h1, l1 = ax[0].get_legend_handles_labels(); h2, l2 = t.get_legend_handles_labels()
    m, s = stats(rows, "exposure", EXPOSURE, "bg")
    ax[2].fill_between(EXPOSURE, m - s, m + s, color=band, lw=0)
    ax[2].plot(EXPOSURE, m, "o-", color=c, lw=1.8, ms=4, label="background level")
    ax[2].axhspan(L["bg_min"], L["bg_max"], color="#e3f1e3", zorder=0, label="accepted range")
    ax[2].set_xlabel("brightness (1 = set)"); ax[2].set_ylabel("background level")
    ax[2].set_title("too dark / too bright"); ax[2].set_ylim(0.3, 1.05)
    h3, l3 = ax[2].get_legend_handles_labels()
    fig.legend(h1 + h2 + h3, l1 + l2 + l3, frameon=False, ncol=5, loc="lower center", fontsize=8.5,
               handlelength=1.6, columnspacing=1.2)
    for a in ax:
        a.spines[["top"]].set_visible(False)
    for a in (ax[1], ax[2]):
        a.spines[["right"]].set_visible(False)
    fig.tight_layout(rect=(0, 0.08, 1, 1)); fig.savefig(path)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "../results")
