"""One field under each fault, with the quality-check result (figure for the log).

    python make_examples.py ../results/qc_examples.png
"""
import sys

import matplotlib.pyplot as plt
import numpy as np

import quality_check as qc
from sim_camera import SimCamera

plt.rcParams.update({"font.size": 9.5})

CASES = [("good", {}),
         ("tray shaking (40 µm)", dict(shake_um=40)),
         ("slide not flat (300 µm)", dict(defocus_um=300)),
         ("light flash (+35 %)", dict(exposure=1.35)),
         ("LED weaker (−28 %)", dict(exposure=0.72)),
         ("LED moved (whole field)", dict(led_tilt=0.15))]
WHY = {"blur": "not sharp", "bright": "too bright", "dark": "too dark", "uneven": "uneven light"}


def main(path):
    cam = SimCamera(seed=21)
    dark, flat = cam.dark(), cam.capture(empty=True)
    cam.load_field()
    fig, axs = plt.subplots(2, 3, figsize=(7.4, 4.3), dpi=300)
    axs = axs.flat
    for a, (title, kw) in zip(axs, CASES):
        img = cam.capture(**kw)
        ok, why, m = qc.check(img, dark, flat)
        h, w = img.shape
        if "led_tilt" in kw:
            view = img                                    # uneven light only shows on the whole field
        else:
            cy, cx = int(0.3 * h), w // 2
            view = img[cy - 150:cy + 150, cx - 245:cx + 245]
        a.imshow(view, cmap="gray", vmin=0, vmax=1, interpolation="lanczos", aspect="auto")
        a.set_xticks([]); a.set_yticks([])
        verdict = "PASS" if ok else "FAIL: " + ", ".join(WHY[r] for r in why)
        a.set_title(title, fontsize=10)
        a.set_xlabel(f"sharpness {m['sharp']:.1f}, light {m['bg']:.2f}\n{verdict}", fontsize=9.5,
                     color="#2e9e5b" if ok else "#c0392b")
        for sp in a.spines.values():
            sp.set_edgecolor("#2e9e5b" if ok else "#c0392b"); sp.set_linewidth(2)
    fig.tight_layout(); fig.savefig(path)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "../results/qc_examples.png")
