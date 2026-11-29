"""Classifier accuracy against image quality.

Trains a classifier on clean wing crops (300 x 300 px, like the Week 2 chain), then
tests it on copies of the test set degraded by the imager model: lower NA, defocus
and fewer photons. Writes results.csv, accuracy_vs_quality.png and example images.

    python run_study.py --data /path/to/crops --model resnet18 --pretrained   # Colab, real wings
    python run_study.py --data /tmp/synth --model small --epochs 12           # quick test
The data folder needs index.csv with columns file, label, px_um (crop pixel size in um).
"""
import argparse
import csv
import os
import time

import matplotlib.pyplot as plt

plt.rcParams.update({"font.size": 12, "axes.labelsize": 13, "legend.fontsize": 11})
import numpy as np
import torch
import torch.nn as nn
from PIL import Image

import imager_model as im

OUT_PX = 300


def load_index(data):
    with open(os.path.join(data, "index.csv")) as f:
        rows = list(csv.DictReader(f))
    labels = sorted({r["label"] for r in rows})
    return rows, labels


def split(rows, test_frac, seed=0):
    rng = np.random.default_rng(seed)
    train, test = [], []
    for lab in sorted({r["label"] for r in rows}):
        group = [r for r in rows if r["label"] == lab]
        rng.shuffle(group)
        k = int(round(len(group) * test_frac))
        test += group[:k]; train += group[k:]
    return train, test


def read_crop(data, row):
    a = np.asarray(Image.open(os.path.join(data, row["file"])).convert("L"), dtype=np.float32) / 255
    return a, float(row["px_um"])


def small_cnn(n_classes):
    def block(i, o):
        return nn.Sequential(nn.Conv2d(i, o, 3, padding=1), nn.BatchNorm2d(o), nn.ReLU(), nn.MaxPool2d(2))
    return nn.Sequential(block(1, 16), block(16, 32), block(32, 64), block(64, 64), block(64, 96),
                         nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Dropout(0.3), nn.Linear(96, n_classes))


def resnet18(n_classes, pretrained):
    import torchvision
    m = torchvision.models.resnet18(weights="IMAGENET1K_V1" if pretrained else None)
    w = m.conv1.weight.data.sum(1, keepdim=True)        # grayscale input
    m.conv1 = nn.Conv2d(1, 64, 7, 2, 3, bias=False); m.conv1.weight.data = w
    m.fc = nn.Linear(m.fc.in_features, n_classes)
    return m


def to_tensor(imgs):
    x = torch.tensor(np.stack(imgs), dtype=torch.float32)[:, None]
    return (x - 0.5) / 0.25


def augment(x, rng):
    if rng.random() < 0.5: x = x[:, ::-1]
    if rng.random() < 0.5: x = x[::-1, :]
    return np.clip(x * rng.uniform(0.9, 1.1) + rng.uniform(-0.05, 0.05), 0, 1).copy()


def train(model, xs, ys, epochs, lr, dev, seed=0):
    rng = np.random.default_rng(seed)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs)
    lossf = nn.CrossEntropyLoss()
    for ep in range(epochs):
        model.train()
        order = rng.permutation(len(xs)); total = 0.0
        for i in range(0, len(order), 16):
            idx = order[i:i + 16]
            xb = to_tensor([augment(xs[j], rng) for j in idx]).to(dev)
            yb = torch.tensor([ys[j] for j in idx]).to(dev)
            opt.zero_grad(); loss = lossf(model(xb), yb); loss.backward(); opt.step()
            total += loss.item() * len(idx)
        sched.step()
        print(f"epoch {ep + 1:2d}/{epochs}  loss {total / len(xs):.3f}")


@torch.no_grad()
def accuracy(model, xs, ys, dev):
    model.eval(); hit = 0
    for i in range(0, len(xs), 32):
        pred = model(to_tensor(xs[i:i + 32]).to(dev)).argmax(1).cpu().numpy()
        hit += int((pred == np.array(ys[i:i + 32])).sum())
    return hit / len(xs)


def family(level):
    if "defocus_um" in level: return "defocus", level["defocus_um"]
    if "na" in level: return "NA", level["na"]
    if "photons" in level: return "photons", level["photons"]
    return "clean", 0


def plot(results, f_nyq, out):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.6), dpi=220)
    clean = [r for r in results if r["family"] == "clean"][0]["accuracy"]
    for fam, c, mk in (("NA", "#2f4f7f", "o"), ("defocus", "#d0782f", "s")):
        rs = [r for r in results if r["family"] == fam]
        a1.plot([r["mtf"] for r in rs], [r["accuracy"] for r in rs], mk + "-", color=c, lw=2.2, ms=8,
                label="lower NA" if fam == "NA" else "defocus at NA 0.06")
    m_design = float(im.otf_at(f_nyq, 0.06, 0))          # our objective, in focus
    a1.axvline(m_design, color="#888", ls="--", lw=1)
    a1.text(m_design - 0.01, 0.06, "design point\nNA 0.06 ", fontsize=11, color="#666", ha="right",
            transform=a1.get_xaxis_transform())
    a1.axhline(clean, color="#2f9c95", lw=1, ls=":")
    a1.set_xlabel(f"MTF at the classifier Nyquist frequency ({f_nyq:.0f} lp/mm)")
    a1.set_ylabel("test accuracy"); a1.set_ylim(0, 1.05); a1.set_xlim(-0.05, 1.05)
    a1.legend(frameon=False, loc="upper left", bbox_to_anchor=(0.0, 0.93))
    a1.set_title("blur", fontsize=13)
    rs = [r for r in results if r["family"] == "photons"]
    a2.semilogx([r["param"] for r in rs], [r["accuracy"] for r in rs], "o-", color="#9b4dca", lw=2.2, ms=8)
    a2.axhline(clean, color="#2f9c95", lw=1, ls=":", label="clean images")
    a2.set_xlabel("photons per pixel at full transmission"); a2.set_ylim(0, 1.05)
    a2.legend(frameon=False, loc="lower right")
    a2.set_title("noise", fontsize=13)
    for a in (a1, a2):
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(out)


def replot(out_dir):
    """Redraw the plot from results.csv (Nyquist frequency read from run.log)."""
    with open(os.path.join(out_dir, "results.csv")) as f:
        rs = [dict(r, param=float(r["param"]), mtf=float(r["mtf"]), accuracy=float(r["accuracy"]))
              for r in csv.DictReader(f)]
    f_nyq = float(open(os.path.join(out_dir, "run.log")).read().split("classifier input:")[1].split("lp/mm")[0])
    plot(rs, f_nyq, os.path.join(out_dir, "accuracy_vs_quality.png"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--replot", help="redraw the plot of an earlier run folder and stop")
    ap.add_argument("--out", default="results")
    ap.add_argument("--model", choices=["small", "resnet18"], default="resnet18")
    ap.add_argument("--pretrained", action="store_true")
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--test-frac", type=float, default=0.4)
    args = ap.parse_args()
    if args.replot:
        return replot(args.replot)
    os.makedirs(args.out, exist_ok=True)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    torch.manual_seed(0)

    rows, labels = load_index(args.data)
    tr, te = split(rows, args.test_frac)
    lab_id = {l: i for i, l in enumerate(labels)}
    print(f"{len(tr)} train, {len(te)} test, classes {labels}, device {dev}")

    xs_tr, ys_tr = [], []
    for r in tr:
        crop, _ = read_crop(args.data, r)
        xs_tr.append(im.to_classifier(crop, OUT_PX)); ys_tr.append(lab_id[r["label"]])
    model = (small_cnn(len(labels)) if args.model == "small" else resnet18(len(labels), args.pretrained)).to(dev)
    t0 = time.time()
    train(model, xs_tr, ys_tr, args.epochs, args.lr, dev)
    print(f"training {time.time() - t0:.0f} s")

    crops = [read_crop(args.data, r) for r in te]
    ys_te = [lab_id[r["label"]] for r in te]
    fov_mm = np.median([c.shape[0] * p for c, p in crops]) / 1000
    f_nyq = OUT_PX / (2 * fov_mm)                       # lp/mm at the classifier input
    results, examples = [], []
    for k, lv in enumerate(im.LEVELS):
        rng = np.random.default_rng(100 + k)
        params = {key: v for key, v in lv.items() if key != "name"}
        xs = [im.degrade(c, p, rng=rng, out_px=OUT_PX, **params) for c, p in crops]
        acc = accuracy(model, xs, ys_te, dev)
        fam, val = family(lv)
        mtf = float(im.otf_at(f_nyq, lv["na"], lv.get("defocus_um", 0))) if "na" in lv else 1.0
        results.append(dict(level=lv["name"], family=fam, param=val, mtf=round(mtf, 3), accuracy=round(acc, 3)))
        examples.append((lv["name"], xs[0]))
        print(f"{lv['name']:16s} MTF {mtf:6.3f}  accuracy {acc:.3f}")

    with open(os.path.join(args.out, "results.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0])); w.writeheader(); w.writerows(results)
    plot(results, f_nyq, os.path.join(args.out, "accuracy_vs_quality.png"))

    # one test image at every level, centre crop enlarged so the fine detail shows
    n = len(examples); cols = 6; rws = int(np.ceil(n / cols))
    fig, axs = plt.subplots(rws, cols, figsize=(cols * 2, rws * 2.2), dpi=150)
    for a in axs.flat: a.axis("off")
    for a, (name, x) in zip(axs.flat, examples):
        c = OUT_PX // 2
        a.imshow(x[c - 50:c + 50, c - 50:c + 50], cmap="gray", vmin=0, vmax=1, interpolation="nearest")
        a.set_title(name, fontsize=8)
    fig.tight_layout(); fig.savefig(os.path.join(args.out, "examples.png"))
    torch.save(model.state_dict(), os.path.join(args.out, "classifier.pt"))
    print(f"Nyquist at the classifier input: {f_nyq:.1f} lp/mm (FOV {fov_mm:.2f} mm)")


if __name__ == "__main__":
    main()
