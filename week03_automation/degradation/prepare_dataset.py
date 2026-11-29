"""Download a subset of the public wing dataset and cut one square crop per wing.

Dataset: Sauer et al. 2024, "A convolutional neural network to identify mosquito species
(Diptera: Culicidae) of the genus Aedes by wing images", Dryad doi:10.5061/dryad.vx0k6djz9
(1,709 stereomicroscope wing images, 12 taxa, one zip per taxon).

Every crop covers the same field of view in mm (like the fixed field of the imager).
The pixel size is estimated from the wing length: the median wing in the subset is
taken as WING_MM long (change it once the real scale of the images is known).

    python prepare_dataset.py --out wings --taxa An_plumbeus Ae_albopictus An_claviger Cq_richiardii
Dryad now refuses script downloads (HTTP 401): download the zips in a browser and pass
--zips <folder> (file names unchanged, e.g. An_plumbeus.zip).
"""
import argparse
import csv
import glob
import os
import urllib.parse
import zipfile

import numpy as np
import requests
from PIL import Image
from scipy import ndimage
from skimage.filters import threshold_otsu
from skimage.measure import label, regionprops

DOI = "doi:10.5061/dryad.vx0k6djz9"
API = "https://datadryad.org/api/v2"
WORK_PX = 1200               # crop size in pixels, 4x the 300 px classifier input
FOV_MARGIN = 1.15            # field of view = 1.15 x the longest wing
Image.MAX_IMAGE_PIXELS = None


def dryad_files():
    s = requests.Session(); s.headers["User-Agent"] = "swift-wing-study"
    ds = s.get(f"{API}/datasets/{urllib.parse.quote(DOI, safe='')}", timeout=60).json()
    version = ds["_links"]["stash:version"]["href"]
    files, url = [], f"https://datadryad.org{version}/files"
    while url:
        page = s.get(url, timeout=60).json()
        files += page["_embedded"]["stash:files"]
        nxt = page.get("_links", {}).get("next")
        url = f"https://datadryad.org{nxt['href']}" if nxt else None
    return s, {f["path"]: f"https://datadryad.org{f['_links']['stash:download']['href']}" for f in files}


def download(taxa, zip_dir):
    os.makedirs(zip_dir, exist_ok=True)
    s, links = dryad_files()
    for t in taxa:
        path = os.path.join(zip_dir, f"{t}.zip")
        if os.path.exists(path):
            continue
        print("downloading", t)
        with s.get(links[f"{t}.zip"], stream=True, timeout=600) as r:
            if r.status_code == 401:
                raise SystemExit(f"Dryad refused the download of {t}.zip (login required). Download the zips "
                                 f"in a browser from https://doi.org/10.5061/dryad.vx0k6djz9 and pass --zips <folder>.")
            r.raise_for_status()
            with open(path, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)


def wing_geometry(gray):
    """Centre and length (px) of the wing: the largest dark region on the bright slide."""
    s = max(1, max(gray.shape) // 1000)
    small = gray[::s, ::s]
    mask = small < threshold_otsu(small)
    mask = ndimage.binary_opening(ndimage.binary_closing(mask, iterations=3), iterations=2)
    regions = regionprops(label(mask))
    if not regions:
        return None
    r = max(regions, key=lambda q: q.area)
    cy, cx = r.centroid
    return cy * s, cx * s, r.axis_major_length * s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="wings")
    ap.add_argument("--taxa", nargs="+", default=["An_plumbeus", "Ae_albopictus", "An_claviger", "Cq_richiardii"])
    ap.add_argument("--zips", default="zips")
    ap.add_argument("--wing-mm", type=float, default=3.0)
    ap.add_argument("--max-per-taxon", type=int, default=150)
    args = ap.parse_args()

    if not all(os.path.exists(os.path.join(args.zips, f"{t}.zip")) for t in args.taxa):
        download(args.taxa, args.zips)
    raw = os.path.join(args.out, "_raw")
    for t in args.taxa:
        dest = os.path.join(raw, t)
        if not os.path.isdir(dest):
            zipfile.ZipFile(os.path.join(args.zips, f"{t}.zip")).extractall(dest)

    # pass 1: wing position and length in every image
    items = []
    for t in args.taxa:
        files = sorted(f for f in glob.glob(os.path.join(raw, t, "**", "*"), recursive=True)
                       if f.lower().endswith((".jpg", ".jpeg", ".png", ".tif", ".tiff")))
        for f in files[:args.max_per_taxon]:
            g = np.asarray(Image.open(f).convert("L"), dtype=np.float32)
            geo = wing_geometry(g)
            if geo:
                items.append((t, f, *geo))
    lengths = np.array([it[4] for it in items])
    px_um = args.wing_mm * 1000 / np.median(lengths)          # source pixel size
    fov_px = FOV_MARGIN * np.percentile(lengths, 98)           # same field for every wing
    work_um = fov_px * px_um / WORK_PX
    print(f"{len(items)} wings, source pixel {px_um:.2f} um, field of view {fov_px * px_um / 1000:.2f} mm")

    # pass 2: square crops of the same physical size, resampled to WORK_PX
    rows = []
    for t, f, cy, cx, _ in items:
        img = Image.open(f).convert("L")
        h = fov_px / 2
        box = tuple(int(round(v)) for v in (cx - h, cy - h, cx + h, cy + h))
        crop = img.crop(box)                                   # outside the photo: filled below
        a = np.asarray(crop, dtype=np.float32)
        bg = np.median(np.asarray(img, dtype=np.float32))
        x0, y0 = max(0, -box[0]), max(0, -box[1])
        x1, y1 = min(a.shape[1], img.width - box[0]), min(a.shape[0], img.height - box[1])
        filled = np.full_like(a, bg); filled[y0:y1, x0:x1] = a[y0:y1, x0:x1]
        out = Image.fromarray(filled.clip(0, 255).astype(np.uint8)).resize((WORK_PX, WORK_PX), Image.LANCZOS)
        name = os.path.join(t, os.path.splitext(os.path.basename(f))[0] + ".png")
        os.makedirs(os.path.join(args.out, t), exist_ok=True)
        out.save(os.path.join(args.out, name))
        rows.append([name, t, f"{work_um:.3f}"])
    with open(os.path.join(args.out, "index.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["file", "label", "px_um"]); w.writerows(rows)
    print(f"{len(rows)} crops of {WORK_PX} px at {work_um:.2f} um in {args.out}")


if __name__ == "__main__":
    main()
