"""Degradation-aware training: train with the imager model as augmentation.

Two classifiers on the same split: one trained on clean crops only (as in run_study.py),
one trained on crops passed through the imager model with random NA, defocus and photon
count. Both are tested on the same degraded test sets. Writes results.csv and
harmonisation.png (accuracy of both against blur and noise).

    python harmonise.py --data wings --out results_harmonised            # Colab, real wings
    python harmonise.py --data synth --model small --epochs 20 --out results_harm_synth
"""
import argparse
import csv
import os
import time

import matplotlib.pyplot as plt
import numpy as np
import torch
import torch.nn as nn

import imager_model as im
from run_study import (OUT_PX, accuracy, augment, family, load_index, read_crop, resnet18,
                       small_cnn, split, to_tensor)

plt.rcParams.update({"font.size": 12, "axes.labelsize": 13, "legend.fontsize": 11})
_otf = {}


def blur_cached(img, px_um, na, dz):
    """Imager blur with the radial OTF cached per (NA, defocus)."""
    key = (round(na, 3), round(dz, -1))
    if key not in _otf:
        _otf[key] = im.radial_otf(*key)
    f, prof = _otf[key]
    h, w = img.shape
    fr = np.hypot(*np.meshgrid(np.fft.fftfreq(w, px_um * 1e-3), np.fft.fftfreq(h, px_um * 1e-3)))
    return np.clip(np.real(np.fft.ifft2(np.fft.fft2(img) * np.interp(fr, f, prof, right=0.0))), 0, 1)


def random_view(crop, px_um, rng):
    """One random imager condition: blur, noise or both, over the tested range."""
    r = rng.random()
    img = crop
    if r < 0.7:                                               # blur (alone or with noise)
        na = 10 ** rng.uniform(np.log10(0.01), np.log10(0.12))
        dz = rng.uniform(0, 400) if rng.random() < 0.3 else 0.0
        img = blur_cached(img, px_um, na, dz)
    img = im.to_classifier(img, OUT_PX)
    if r > 0.4:                                               # noise (alone or with blur)
        img = im.add_noise(img, 10 ** rng.uniform(1, 3.5), rng=rng)
    return img


def draw(views, rng, clean_share):
    """The clean view (index 0) with probability clean_share, otherwise a degraded one."""
    if len(views) == 1 or rng.random() < clean_share:
        return views[0]
    return views[rng.integers(1, len(views))]


def train(model, pool, ys, epochs, lr, dev, clean_share=0.35, seed=0):
    """pool[i] holds several versions of training image i; one is drawn per batch."""
    rng = np.random.default_rng(seed)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs)
    lossf = nn.CrossEntropyLoss()
    for ep in range(epochs):
        model.train()
        order = rng.permutation(len(pool)); total = 0.0
        for i in range(0, len(order), 16):
            idx = order[i:i + 16]
            xb = to_tensor([augment(draw(pool[j], rng, clean_share), rng) for j in idx]).to(dev)
            yb = torch.tensor([ys[j] for j in idx]).to(dev)
            opt.zero_grad(); loss = lossf(model(xb), yb); loss.backward(); opt.step()
            total += loss.item() * len(idx)
        sched.step()
        print(f"  epoch {ep + 1:2d}/{epochs}  loss {total / len(pool):.3f}")


def plot(rows, f_nyq, out):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.6), dpi=220)
    style = {"clean": ("#2f4f7f", "o", "trained on clean images"),
             "harmonised": ("#d0782f", "s", "degradation-aware training")}
    for m, (c, mk, lab) in style.items():
        rs = sorted((r for r in rows if r["model"] == m and r["family"] in ("clean", "NA")),
                    key=lambda r: r["mtf"])
        a1.plot([r["mtf"] for r in rs], [r["accuracy"] for r in rs], mk + "-", color=c, lw=2.2, ms=7, label=lab)
        rs = [r for r in rows if r["model"] == m and r["family"] == "defocus"]
        a1.plot([r["mtf"] for r in rs], [r["accuracy"] for r in rs], mk, color=c, ms=8, mfc="none", mew=1.8)
        rs = [r for r in rows if r["model"] == m and r["family"] == "photons"]
        a2.semilogx([r["param"] for r in rs], [r["accuracy"] for r in rs], mk + "-", color=c, lw=2.2, ms=7)
    m_design = float(im.otf_at(f_nyq, 0.06, 0))
    a1.axvline(m_design, color="#888", ls="--", lw=1)
    a1.text(m_design - 0.01, 0.04, "design point\nNA 0.06 ", fontsize=11, color="#666", ha="right",
            transform=a1.get_xaxis_transform())
    a2.axhline(0.25, color="#888", lw=1, ls=":")
    a2.text(12, 0.27, "chance", fontsize=11, color="#666")
    a1.set_xlabel(f"MTF at the classifier Nyquist frequency ({f_nyq:.0f} lp/mm)")
    a1.set_ylabel("test accuracy"); a1.set_xlim(-0.05, 1.05)
    a2.set_xlabel("photons per pixel at full transmission")
    a1.set_title("blur (line: lower NA, open: defocus)", fontsize=13); a2.set_title("noise", fontsize=13)
    for a in (a1, a2):
        a.set_ylim(0, 1.05); a.spines[["top", "right"]].set_visible(False)
    h, l = a1.get_legend_handles_labels()
    fig.legend(h, l, frameon=False, ncol=2, loc="lower center")
    fig.tight_layout(rect=(0, 0.08, 1, 1)); fig.savefig(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="results_harmonised")
    ap.add_argument("--model", choices=["small", "resnet18"], default="resnet18")
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--views", type=int, default=6, help="degraded versions per training image")
    ap.add_argument("--clean-share", type=float, default=0.35, help="share of clean views in degradation-aware training")
    ap.add_argument("--test-frac", type=float, default=0.4)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    dev = "cuda" if torch.cuda.is_available() else "cpu"

    rows, labels = load_index(args.data)
    tr, te = split(rows, args.test_frac)                     # same split as run_study.py
    lab_id = {l: i for i, l in enumerate(labels)}
    print(f"{len(tr)} train, {len(te)} test, classes {labels}, device {dev}")

    t0 = time.time(); rng = np.random.default_rng(1)
    clean_pool, harm_pool, ys = [], [], []
    for r in tr:
        crop, px = read_crop(args.data, r)
        clean = im.to_classifier(crop, OUT_PX)
        clean_pool.append([clean])
        harm_pool.append([clean] + [random_view(crop, px, rng) for _ in range(args.views)])
        ys.append(lab_id[r["label"]])
    print(f"training views ready ({time.time() - t0:.0f} s)")

    models = {}
    for name, pool in (("clean", clean_pool), ("harmonised", harm_pool)):
        torch.manual_seed(0)
        m = (small_cnn(len(labels)) if args.model == "small" else resnet18(len(labels), True)).to(dev)
        print(f"training on {name} views")
        train(m, pool, ys, args.epochs, args.lr, dev, args.clean_share)
        models[name] = m

    crops = [read_crop(args.data, r) for r in te]
    ys_te = [lab_id[r["label"]] for r in te]
    fov_mm = np.median([c.shape[0] * p for c, p in crops]) / 1000
    f_nyq = OUT_PX / (2 * fov_mm)
    out = []
    print(f"{'level':16s} {'MTF':>6s}  clean-trained  harmonised")
    for k, lv in enumerate(im.LEVELS):
        rng = np.random.default_rng(100 + k)                 # same test images as run_study.py
        params = {key: v for key, v in lv.items() if key != "name"}
        xs = [im.degrade(c, p, rng=rng, out_px=OUT_PX, **params) for c, p in crops]
        fam, val = family(lv)
        mtf = float(im.otf_at(f_nyq, lv["na"], lv.get("defocus_um", 0))) if "na" in lv else 1.0
        accs = {n: accuracy(m, xs, ys_te, dev) for n, m in models.items()}
        for n, a in accs.items():
            out.append(dict(model=n, level=lv["name"], family=fam, param=val, mtf=round(mtf, 3), accuracy=round(a, 3)))
        print(f"{lv['name']:16s} {mtf:6.3f}  {accs['clean']:13.3f}  {accs['harmonised']:10.3f}")

    with open(os.path.join(args.out, "results.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
    plot(out, f_nyq, os.path.join(args.out, "harmonisation.png"))
    print(f"Nyquist at the classifier input: {f_nyq:.1f} lp/mm (FOV {fov_mm:.2f} mm)")


if __name__ == "__main__":
    main()
