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

## Pipeline test on synthetic wings (not a result about real wings)

240 synthetic wings, 4 classes (dark tip patch yes/no × spot period 36 or 24 µm), small CNN.
Clean accuracy 1.00; it drops to 0.85 at NA 0.12 and to 0.50 at NA 0.06, where only the coarse
feature still separates the classes; below NA 0.02 it is at chance (0.25). The classifier was trained
on sharp images only and loses the fine feature even where the eye sees little change. Whether real
wings and a real classifier behave like this is what the Colab run on the dataset will show.

![synthetic](results_synthetic/accuracy_vs_quality.png)

## Run

```bash
pip install numpy scipy scikit-image pillow matplotlib torch torchvision requests
python make_synthetic.py synth 60
python run_study.py --data synth --model small --epochs 20 --out results_synthetic
python prepare_dataset.py --out wings --zips zips   # real wings: the 4 zips from Dryad, downloaded in a browser
python run_study.py --data wings --model resnet18 --pretrained --out results_real
```

## Next

Train with the imager model applied as augmentation and compare both curves: this is the first
test of optical harmonisation (making images from different devices look alike to the classifier).

Data: F. G. Sauer et al., Sci. Rep. 14, 3094 (2024); data doi:10.5061/dryad.vx0k6djz9.
