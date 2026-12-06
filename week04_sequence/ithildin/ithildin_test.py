"""BNITM's ITHILDIN classifier on the degraded wings of the Week 3 study.

Same test wings and the same imager model (blur, defocus, photon noise) as
week03_automation/degradation, but classified by ITHILDIN's CNN (Nolte et al. 2026)
with its own preprocessing (background removal, alignment, contrast enhancement).
Only the 3 test taxa that ITHILDIN knows are scored; An. plumbeus is not in its list.

Colab (after the Week 3 cells, so that wings/ exists):
    !git clone -q https://github.com/KNolte19/ITHILDIN.git /content/ITHILDIN
    !pip -q install rembg onnxruntime segmentation-models-pytorch albumentations tifffile standard-imghdr
    !python ithildin_test.py --data wings --ithildin /content/ITHILDIN --out results_ithildin
"""
import argparse
import csv
import os
import sys
import time

import numpy as np
from PIL import Image

import imager_model as im

TAXA = {"Ae_albopictus": "Aedes albopictus",
        "An_claviger": "Anopheles claviger-petragnani-pair",
        "Cq_richiardii": "Coquillettidia richiardii"}
LEVELS = [("clean", {}), ("na_0.060", dict(na=0.06)), ("na_0.020", dict(na=0.02)), ("na_0.010", dict(na=0.01)),
          ("defocus_200um", dict(na=0.06, defocus_um=200)), ("defocus_400um", dict(na=0.06, defocus_um=400)),
          ("photons_1000", dict(photons=1000)), ("photons_300", dict(photons=300)),
          ("photons_100", dict(photons=100)), ("photons_30", dict(photons=30)), ("photons_10", dict(photons=10))]
# Week 3 results on the same test split (4 taxa): clean-trained (run_study) and degradation-aware (harmonise.py)
WEEK3 = {"clean": (0.983, 0.966), "na_0.060": (0.983, 0.966), "na_0.020": (0.923, 0.966), "na_0.010": (0.855, 0.966),
         "defocus_200um": (0.940, 0.966), "defocus_400um": (0.863, 0.966), "photons_1000": (0.342, 0.983),
         "photons_300": (0.333, 0.974), "photons_100": (0.248, 0.966), "photons_30": (0.248, 0.923),
         "photons_10": (0.248, 0.718)}
MTF = {"clean": 1.0, "na_0.060": 0.844, "na_0.020": 0.541, "na_0.010": 0.154,   # Week 3, at 26.9 lp/mm
       "defocus_200um": 0.556, "defocus_400um": 0.064}
CLASSIFIER_PX = 300          # Week 3: photons are counted per classifier pixel (crop of 1200 px -> 300 px)


def split(rows, test_frac=0.4, seed=0):
    """Same split as run_study.py, so the test wings are the Week 3 test wings."""
    rng = np.random.default_rng(seed)
    test = []
    for lab in sorted({r["label"] for r in rows}):
        group = [r for r in rows if r["label"] == lab]
        rng.shuffle(group)
        test += group[:int(round(len(group) * test_frac))]
    return test


def degrade(crop, px_um, rng, na=None, defocus_um=0.0, photons=None):
    img = crop
    if na:
        img = np.clip(im.blur(img, px_um, na, defocus_um), 0, 1)
    if photons:
        per_px = photons * (CLASSIFIER_PX / crop.shape[0]) ** 2       # same light per area as Week 3
        img = im.add_noise(img, per_px, rng=rng)
    return np.clip(img, 0, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="Week 3 crop folder with index.csv")
    ap.add_argument("--ithildin", required=True, help="cloned ITHILDIN repository")
    ap.add_argument("--out", default="results_ithildin")
    ap.add_argument("--limit", type=int, default=0, help="use only this many test wings (quick check)")
    args = ap.parse_args()
    data, out = os.path.abspath(args.data), os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    with open(os.path.join(data, "index.csv")) as f:
        rows = list(csv.DictReader(f))
    test = split(rows)
    plumbeus = [r for r in test if r["label"] == "An_plumbeus"]
    test = [r for r in test if r["label"] in TAXA]
    if args.limit:
        test = test[:args.limit]
    print(f"{len(test)} test wings of {sorted(TAXA)} (+{len(plumbeus)} An_plumbeus, not in ITHILDIN's list)")

    os.chdir(args.ithildin); sys.path.insert(0, os.getcwd())       # ITHILDIN loads its models by relative path
    from config import update_config
    from config_loader import get_config
    update_config("culicidae"); cfg = get_config("culicidae")
    from transform import image_processing as ip
    from predictor import prediction
    import rembg
    sess = rembg.new_session("u2net")                               # the default of the rembg version ITHILDIN pins
    species = cfg["classifier_species_list"]

    def classify(gray):
        rgb = np.repeat((gray * 255).astype(np.uint8)[..., None], 3, axis=2)
        fg, mask = ip.remove_background(rgb, bg_session=sess)
        al, mask_al = ip.align(fg, mask, background_padding=20)
        x = ip.transform_image((al / 255.0).astype(np.float32), mask_al, contrast="Strong",
                               resize_size=cfg["classifier_image_size"][0])
        p = prediction.run_classification(x, "culicidae", calibration=True)
        return species[int(np.argmax(p))]

    results, preds = [], []
    t0 = time.time()
    for k, (name, kw) in enumerate(LEVELS):
        rng = np.random.default_rng(100 + k)
        hit = 0
        for r in test:
            crop = np.asarray(Image.open(os.path.join(data, r["file"])).convert("L"), dtype=np.float32) / 255
            try:
                pred = classify(degrade(crop, float(r["px_um"]), rng, **kw))
            except Exception as e:                                   # wing not found in the picture
                pred = f"failed: {type(e).__name__}"
            hit += pred == TAXA[r["label"]]
            preds.append(dict(level=name, file=r["file"], label=r["label"], predicted=pred))
        acc = hit / len(test)
        results.append(dict(level=name, accuracy=round(acc, 3), week3_clean_trained=WEEK3[name][0],
                            week3_harmonised=WEEK3[name][1]))
        print(f"{name:15s} ITHILDIN {acc:.3f}   ({time.time() - t0:.0f} s)")
    for name, fn in (("results.csv", results), ("predictions.csv", preds)):
        with open(os.path.join(out, name), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(fn[0])); w.writeheader(); w.writerows(fn)
    plot(results, os.path.join(out, "ithildin_vs_week3.png"))
    print(f"written to {out}")


def plot(results, path):
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9.5, "axes.labelsize": 10, "legend.fontsize": 9})
    r = {x["level"]: x for x in results}
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.4, 2.73), dpi=300)
    series = (("ITHILDIN (BNITM)", "accuracy", "#2e9e5b", "D"),
              ("ours, trained on clean images", "week3_clean_trained", "#2f4f7f", "o"),
              ("ours, degradation-aware training", "week3_harmonised", "#d0782f", "s"))
    blur = ["clean", "na_0.060", "na_0.020", "na_0.010"]
    noise = [("photons_1000", 1000), ("photons_300", 300), ("photons_100", 100), ("photons_30", 30), ("photons_10", 10)]
    for lab, key, c, mk in series:
        a1.plot([MTF[l] for l in blur], [r[l][key] for l in blur], mk + "-", color=c, lw=1.8, ms=4.5, label=lab)
        a1.plot([MTF[l] for l in ("defocus_200um", "defocus_400um")],
                [r[l][key] for l in ("defocus_200um", "defocus_400um")], mk, color=c, ms=5.5, mfc="none", mew=1.4)
        a2.semilogx([p for _, p in noise], [r[l][key] for l, _ in noise], mk + "-", color=c, lw=1.8, ms=4.5)
    a1.axvline(0.844, color="#888", ls="--", lw=1)
    a1.text(0.83, 0.05, "design point\nNA 0.06 ", ha="right", fontsize=8.5, color="#666")
    a1.set_xlabel("MTF at 27 lp/mm (open: defocus)"); a1.set_ylabel("test accuracy")
    a2.set_xlabel("photons per classifier pixel"); a1.set_title("blur"); a2.set_title("noise")
    for a in (a1, a2):
        a.set_ylim(0, 1.05); a.spines[["top", "right"]].set_visible(False)
    h, l = a1.get_legend_handles_labels()
    fig.legend(h, l, frameon=False, ncol=3, loc="lower center", fontsize=8.5, columnspacing=1.2)
    fig.tight_layout(rect=(0, 0.1, 1, 1)); fig.savefig(path)


if __name__ == "__main__":
    main()
