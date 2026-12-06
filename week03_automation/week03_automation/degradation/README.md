# Degradation study: how good must the optics be for the classifier?

Wing images are degraded with a model of the imager (lower NA, defocus, fewer photons),
and the accuracy of a classifier trained on clean images is measured at every level.
The x axis of the main plot is the system MTF at the classifier's Nyquist frequency,
the same quantity as in the Week 2 calculation (MTF = 0.49 at NA 0.06).

## Files

| File | Purpose |
|---|---|
| `imager_model.py` | OTF of a circular pupil with defocus (numerical, scalar paraxial), Poisson-Gaussian noise, resampling to 300 px, list of degradation levels |
| `prepare_dataset.py` | reads 4 taxa of the Sauer et al. (2024) wing dataset (zips downloaded from Dryad in a browser; Dryad refuses script downloads), cuts square crops of equal field of view |
| `make_synthetic.py` | synthetic wings with one coarse and one fine feature, to test the pipeline without the dataset |
| `run_study.py` | trains on clean crops, tests on every degradation level, writes `results.csv` and plots |
| `harmonise.py` | degradation-aware training: a second classifier trained through the imager model (random blur, defocus, noise), compared with the first |
| `degradation_study_colab.ipynb` | the whole run on Colab (GPU) |
| `results_synthetic/` | pipeline test on synthetic wings |

## Check of the optical model

`python imager_model.py` gives MTF = 0.491 at 89.8 lp/mm for NA 0.06 (closed form and numerical OTF agree),
the value from the Week 2 hand calculation.

## Degradation levels

| Family | Values |
|---|---|
| NA (in focus) | 0.12, 0.06, 0.045, 0.03, 0.02, 0.015, 0.01 |
| defocus at NA 0.06 | 50, 100, 200, 400 µm (depth of field λ/NA² ≈ 150 µm) |
| photons per pixel at full transmission | 1000, 300, 100, 30, 10 (read noise 3 e⁻) |

## Assumptions

- White LED, λ = 0.55 µm; incoherent imaging; defocus as a quadratic pupil phase.
- The dataset gives no pixel size here, so the median wing is taken as 3.0 mm long (`--wing-mm`).
  This sets the absolute frequency scale, not the ranking of the levels.
- All crops share one field of view (1.15 × the longest wing), like the fixed field of the imager,
  and are resampled to 300 × 300 px for the classifier.

## Correction (09.12.2026)

The results below hold with three limits, listed in the Week 4 log:

- **Scale.** Every crop covers a fixed 5.58 mm field, so the study tests 26.9 lp/mm at the
  classifier, not the 89.8 lp/mm of the Week 2 worst case (smallest *Ae. aegypti* wing, 1.67 mm).
  At NA 0.06 the in-focus MTF is 0.84 here against 0.49 there. The blur and defocus margins below
  hold at 26.9 lp/mm only. At 89.8 lp/mm the MTF at NA 0.06 is 0.29 at 100 µm defocus and almost 0
  at 200 µm.
- **Single runs.** Every accuracy is one training run. Two runs with the same data gave 0.34 and 0.89
  at 1000 photons.
- **Photon units.** Photons are counted per classifier pixel (300 px), which averages many sensor
  pixels. The noise result describes the classifier, not yet the camera.
- **Name.** What was called optical harmonisation is degradation-aware training (training through a
  model of our imager). Optical harmonisation, correcting device images towards the reference
  microscope, is a later step. File names are kept so the Week 3 links still work.

The Week 5 rerun uses per-wing crops as in BNITM's pipeline, the 89.8 lp/mm worst case, 5 runs per
level with the spread, and photons in camera units.

## Result on real wings (Colab, 29.11.2026)

294 wings of 4 taxa (An. plumbeus, Ae. albopictus, An. claviger, Cq. richiardii), 177 for training,
117 for testing; ResNet-18 (ImageNet weights), 15 epochs, trained on clean crops only.
Crops of 5.58 mm field at 300 px, so the classifier Nyquist frequency is 26.9 lp/mm
(pixel size from an assumed 3.0 mm median wing length).

| Level | MTF at 26.9 lp/mm | Accuracy |
|---|---|---|
| clean | 1.000 | 0.983 |
| NA 0.06 (design) | 0.844 | 0.983 |
| NA 0.03 / 0.02 / 0.01 | 0.690 / 0.541 / 0.154 | 0.949 / 0.923 / 0.855 |
| defocus 100 / 200 / 400 µm | 0.765 / 0.556 / 0.064 | 0.983 / 0.940 / 0.863 |
| 1000 / 300 / 100 photons | 1 | 0.342 / 0.333 / 0.248 |

Blur costs little: no loss at the design NA and up to 100 µm defocus, and still 0.86 at NA 0.01.
Noise breaks the classifier: 1000 photons per pixel already gives 0.34 (chance is 0.25),
because it never saw noise during training. One test image is 0.9 %, so differences below
about 2 % are not significant. Files: `results_real/`.

![real](results_real/accuracy_vs_quality.png)

One test wing at every level (centre of the crop, enlarged):

![examples](results_real/examples.png)

## Degradation-aware training (Colab, 29.11.2026)

`harmonise.py` trains a second classifier on the same 177 wings, but each training image is
passed through the imager model with a random NA (0.01 to 0.12), defocus (0 to 400 µm, in 30 %
of the views) and photon count (10 to 3000); a third of the views stay clean. Both classifiers
are tested on the same degraded test sets.

| Level | Clean-trained | Degradation-aware |
|---|---|---|
| clean | 0.983 | 0.966 |
| NA 0.01 | 0.906 | 0.966 |
| defocus 400 µm | 0.940 | 0.966 |
| 1000 photons | 0.889 | 0.983 |
| 300 photons | 0.427 | 0.974 |
| 100 photons | 0.248 | 0.966 |
| 30 photons | 0.248 | 0.923 |
| 10 photons | 0.248 | 0.718 |

The degradation-aware classifier keeps 0.97 from NA 0.12 down to NA 0.01, up to 400 µm defocus
and down to 100 photons per pixel, at the cost of 2 clean test images (0.983 to 0.966).
The clean-trained classifier is not stable against noise: at 1000 photons it gave 0.34 in
`run_study.py` and 0.89 here, with the same data and settings (only the random order of
training differs). Training through the imager model removed this spread in this run; both are tested on the same kind of degradation they could have seen in training, so this is not yet a test on a new device. Files: `results_harmonised/`.

![degradation-aware training](results_harmonised/harmonisation.png)

## Pipeline test on synthetic wings (not a result about real wings)

240 synthetic wings, 4 classes (dark tip patch yes/no × spot period 36 or 24 µm), small CNN.
Clean accuracy 1.00; it drops to 0.85 at NA 0.12 and to 0.50 at NA 0.06, where only the coarse
feature still separates the classes; below NA 0.02 it is at chance (0.25). The classifier was trained
on sharp images only and loses the fine feature even where the eye sees little change. The real-wing run above
shows the same noise weakness but a much milder blur loss.

![synthetic](results_synthetic/accuracy_vs_quality.png)

## Run

```bash
pip install numpy scipy scikit-image pillow matplotlib torch torchvision requests
python make_synthetic.py synth 60
python run_study.py --data synth --model small --epochs 20 --out results_synthetic
python prepare_dataset.py --out wings --zips zips   # real wings: the 4 zips from Dryad, downloaded in a browser
python run_study.py --data wings --model resnet18 --pretrained --out results_real
python harmonise.py --data wings --out results_harmonised
```

## Next

Week 5: rerun with per-wing crops at 89.8 lp/mm, 5 runs per level, photons in camera units, and the
real pixel size of the dataset (asked from BNITM). Then test the degradation-aware classifier on images
from our own imager once it is built.

Data: F. G. Sauer et al., Sci. Rep. 14, 3094 (2024); data doi:10.5061/dryad.vx0k6djz9.
