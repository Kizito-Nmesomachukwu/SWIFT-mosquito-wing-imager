# Week 4: run sequence, automatic quality check, ITHILDIN test

Full imaging run for slides loaded by hand one at a time, with a quality check of every
picture and automatic retakes, the timing table, a bench test for the first session on real
hardware, and the test of BNITM's ITHILDIN classifier on the degraded wings of Week 3.
The firmware is unchanged (`week03_automation/firmware`).

## Folders

| Path | Content |
|---|---|
| `pi/sequence.py` | run sequence: home, dark and flat frame, then per slide: load by hand, 4 fields (move, settle, capture, check, retake), push out |
| `pi/quality_check.py` | sharpness, exposure and evenness of the light, with limits |
| `pi/calibrate_qc.py` | sets the limits from simulated pictures with known faults |
| `pi/sim_camera.py` | simulated HQ camera picture of a field (2 wings) with faults (defocus, shake, exposure, LED tilt) |
| `pi/analyse_run.py` | timing table and timeline plot of a run |
| `pi/make_examples.py` | example pictures with the check result |
| `pi/bench_test.py` | guided first test on the real ESP32 (see `LAB_TEST.md`) |
| `ithildin/ithildin_test.py` | ITHILDIN on the Week 3 test wings at every degradation level (Colab) |
| `ithildin/results_ithildin/` | ITHILDIN accuracy per level, compared with the two Week 3 classifiers |
| `results/` | limit calibration (`qc_calibration.png`) and examples (`qc_examples.png`) |
| `run/20261206_1147/` | test run with 6 slides and injected faults: logs, every picture's check, timing table, timeline |

## Run sequence

```
start      HOME, PITCH 375, dark frame (LED off), flat frame (LED on, empty field), check the light
per slide  tray to the tower -> "drop slide n, press Enter" -> 4 fields:
             move (NEXT) -> settle 0.3 s -> capture -> check
             failed: retake after a longer settle (+0.5 s); the same exposure fault twice:
             exposure corrected and retaken; still failing after 2 retakes: field flagged
           a field flagged as blurred marks the slide "reseat" (no more blur retakes on it)
           -> slide pushed out to the spring platform, taken off by hand
```

```bash
pip install -r ../week03_automation/requirements.txt scipy pillow
cd pi
python sequence.py --sim ../../week03_automation/sim/swift_board_sim --slides 6 --auto --faults
python analyse_run.py ../run/<stamp>
python sequence.py --port COM5 --slides 2                 # real ESP32, simulated pictures
python sequence.py --port /dev/ttyUSB0 --slides 2 --camera  # on the Pi with the HQ camera
```

## Quality check

| Check | Number | Limit | Set from |
|---|---|---|---|
| sharp enough | edge strength after light smoothing / after strong smoothing, in the wing region | ≥ 4.3 | mean score at 200 µm focus error, where Week 3 accuracy started to drop (at the 27 lp/mm of that study; reset after the Week 5 rerun at 90 lp/mm) |
| exposed right | background level (95th percentile); clipped pixels | 0.65 to 0.92; ≤ 0.2 % | signal well above the noise, without clipping |
| light even | darkest / brightest background in a 4 x 3 grid after flat-field correction | ≥ 0.90 | changes of the light after the flat frame |
| before the run | evenness of the raw flat frame | ≥ 0.70 | worse cannot be corrected well |

Share of pictures passing (12 simulated fields each):

| Focus error (µm) | 0 | 100 | 150 | 200 | 250 | 300 |
|---|---|---|---|---|---|---|
| passed | 1.00 | 1.00 | 0.83 | 0.58 | 0.08 | 0.00 |

| Tray shake (µm) | 0 | 15 | 30 | 45 | 60 | 80 |
|---|---|---|---|---|---|---|
| passed | 1.00 | 1.00 | 0.67 | 0.33 | 0.17 | 0.08 |

Brightness 0.8 to 1.1 of the set exposure passes, 0.7 and below or 1.2 and above fails; an LED
tilt of 5 % passes, 10 % fails.

![calibration](results/qc_calibration.png)
![examples](results/qc_examples.png)

## Timing (simulated firmware, 6 slides)

| Step | Time |
|---|---|
| once per run: home + dark and flat frame | 7.2 s |
| tray back to the tower | 3.3 s |
| slide drops and rests (assumed) | 0.5 s |
| moves to the 4 fields | 3.6 s |
| settle (4 x 0.3 s) | 1.2 s |
| capture (4 x 0.5 s, assumed until measured on the Pi) | 2.0 s |
| quality check (4 pictures, this computer) | 0.6 s |
| push out to the platform | 1.7 s |
| **machine time per slide, no retakes** | **12.9 s** |
| machine time per slide with the injected faults | 14.3 s |
| one retake | 1.4 s |
| slides per hour: machine only / +5 s hand time / +10 s hand time | 279 / 201 / 157 |

Faults injected in the test run: tray shake when the settle is short (10 % of pictures at
0.3 s), slide 3 not lying flat (300 µm out of focus), 6 % light flashes, LED output down to
72 % from slide 5. Result: 30 pictures, 6 retakes, the shaken picture and the weak LED fixed by
retakes, the 4 fields of slide 3 flagged with the advice to reseat it.

![timeline](run/20261206_1147/run_timeline.png)

## ITHILDIN test (Colab)

Run after the Week 3 cells in `week03_automation/degradation` (so that `wings/` exists), with
`ithildin_test.py` uploaded next to `run_study.py`:

```
!git clone -q https://github.com/KNolte19/ITHILDIN.git /content/ITHILDIN
!pip -q install rembg onnxruntime segmentation-models-pytorch albumentations tifffile standard-imghdr
!python ithildin_test.py --data wings --ithildin /content/ITHILDIN --out results_ithildin
```

Only *Ae. albopictus*, *An. claviger* and *Cq. richiardii* are scored; *An. plumbeus* is not in
ITHILDIN's species list.

Result (113 test wings, one run):

| Level | ITHILDIN | Week 3 clean-trained | Week 3 degradation-aware |
|---|---|---|---|
| clean | 0.903 | 0.983 | 0.966 |
| NA 0.06 / 0.02 / 0.01 | 0.885 / 0.885 / 0.850 | 0.983 / 0.923 / 0.855 | 0.966 / 0.966 / 0.966 |
| defocus 200 / 400 µm | 0.867 / 0.885 | 0.940 / 0.863 | 0.966 / 0.966 |
| 1000 / 300 / 100 photons | 0.274 / 0.142 / 0.035 | 0.342 / 0.333 / 0.248 | 0.983 / 0.974 / 0.966 |
| 30 / 10 photons | 0.018 / 0.027 | 0.248 / 0.248 | 0.923 / 0.718 |

Blur costs ITHILDIN little (0.85 at NA 0.01); noise breaks it, as it does our clean-trained
classifier. At 1000 and 300 photons every wing is still found, but 82 and 91 of the 113 are named as
species outside the three tested; from 100 photons down the background removal also fails on 36
(100), 56 (30) and 66 (10) wings (`predictions.csv`). ITHILDIN chooses among all its species and gets grey images, while the Week 3
classifiers chose among 4 taxa (117 test wings), so the clean values are not directly comparable.
The Week 3 limits apply: 27 lp/mm at the classifier, photons per classifier pixel, one run.

![ithildin](ithildin/results_ithildin/ithildin_vs_week3.png)

## Not yet measured

Capture time of the HQ camera, the check time on the Pi, the drop and settle times of the
real tray and the hand time. The fault model (shake against settle time) is an assumption
until the tray is built.
