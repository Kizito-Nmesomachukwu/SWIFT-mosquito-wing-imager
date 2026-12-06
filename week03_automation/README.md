# SWIFT: A Low-Cost Standardised Imaging System for AI-Based Mosquito Wing Classification

**Course:** Frugal Photonics for Global Health, WS 2026/27, Friedrich Schiller University Jena
**Challenge:** 1, Variant 1: AI Microscope (partner: Bernhard Nocht Institute for Tropical Medicine, Hamburg)
**Author:** Kizito Nmesomachukwu Odizilike

SWIFT is a frugal imager for mosquito wings: portable, built from widely available parts, and
designed so that every device produces images an AI classifier can use. This repository is the
weekly development log of the project, one folder per week, each with its own code, results,
figures and README.

## Background

Vector-borne diseases such as malaria and dengue cause millions of infections each year, and
their control depends on identifying the mosquito species present [3]. Identification
currently relies on trained entomologists, who are increasingly rare, or on expensive
equipment such as a stereo microscope with an integrated camera system, at about €12,000 [3].

Convolutional neural networks (CNNs) can classify mosquito species from images of their wings,
which outperformed full-body images in a direct comparison (87.6% against 78.9% accuracy) [1].
Two problems limit practical use:

- **Device dependence.** Models lose about 14% mean accuracy on images from a device not
  included in training, even with extensive augmentation [1].
- **Unstandardised data.** An open collection of 18,104 wing images was captured with
  exposure and lighting that varied between projects [2].

In tropical regions such as Ghana, local species often differ from those in existing European
datasets, so an affordable on-site imager would also let the training data grow to cover them
[3].

## Aim

Build and characterise a low-cost wing imager that:

1. delivers image quality sufficient for AI classification, comparable to a stereo
   microscope with camera [3];
2. acquires images under fixed, reproducible settings (illumination, exposure, white balance),
   addressing the device dependence reported in [1];
3. is computer-controlled for automated acquisition and outputs images in the format the
   classifier expects [1, 3];
4. is portable and can be rebuilt from widely available parts [3].

The approach is requirements first: derive the optical performance the classifier actually
needs, design to it, then measure the prototype against it with standard targets and,
finally, with the classifier itself.

## Repository Structure

```
SWIFT-mosquito-wing-imager/
├── README.md                     # this file
├── week01_concept_animation/     # optical layout, 3D concept model and animation (Blender, Python)
├── week02_requirements_spec/     # optical requirements (w2_requirements_spec.py, hand calculation),
│                                 # control architecture (Pi, ESP32, driver, limit switch)
├── week03_automation/            # ESP32 firmware, simulated tray, Pi serial link and tests,
│   │                             # slide-loader animation
│   └── degradation/              # classifier accuracy against blur and noise; degradation-aware training
└── week04_sequence/              # run sequence, timing, automatic quality check with retake,
                                  # ITHILDIN test, bench-test guide for the first hardware session
```

Each week folder has its own README and `requirements.txt` and runs on its own.

## Weekly Log

| Week | Dates | Folder | Focus | Status |
|---|---|---|---|---|
| 1 | 10 to 17 Nov 2026 | [week01_concept_animation](week01_concept_animation/) | Team organisation, optical layout, concept animation | Complete |
| 2 | 18 to 24 Nov 2026 | [week02_requirements_spec](week02_requirements_spec/) | Optical requirements, control architecture, components | Complete |
| 3 | 25 Nov to 1 Dec 2026 | [week03_automation](week03_automation/) | ESP32 firmware and serial link (simulated), degradation study, slide-loader animation | Complete |
| 4 | 2 to 8 Dec 2026 | [week04_sequence](week04_sequence/) | Run sequence and timing, automatic quality check, ITHILDIN test | In progress |
| 5 | 9 to 15 Dec 2026 | | Bench test on the real ESP32 and motor; degradation study rerun at 89.8 lp/mm | Planned |
| 6 | 16 to 22 Dec 2026 | | Integration with the prototype, first real images, scale calibration, measured MTF | Planned |
| 7 | 6 to 12 Jan 2027 | | Wing detection, crop and resize; optical harmonisation v1 | Planned |
| 8 | 13 to 19 Jan 2027 | | Classifier test on device images: raw, harmonised, reference | Planned |
| 9 | 20 to 26 Jan 2027 | | Repeatability, error handling, one-button operation | Planned |
| 10 | 27 Jan to 2 Feb 2027 | | Design freeze, build documentation, presentation | Planned |

## Results So Far

- **Optical requirement (Week 2).** For the smallest wing (1.67 mm) at the classifier's 300 px, the
  optics must resolve about 90 lp/mm at the wing, which needs NA ≥ 0.060; a perfect lens there keeps
  49 % contrast. The Pi HQ camera at 1.37× samples about 4.9× finer. Several wings per image are
  possible up to about 15 × 11 mm with a lens of about f/2.5 or brighter.
- **Control (Weeks 3 and 4, simulation).** The ESP32 firmware passes 22 of 22 serial checks on a
  simulated tray. The full run sequence takes about 13 s of machine time per slide, so hand loading
  sets the throughput (157 slides per hour at 10 s of handling). Not yet tested on hardware.
- **Degradation study (Week 3, first run).** At 26.9 lp/mm, blur cost little accuracy and noise
  cost a lot for a classifier trained on clean images; degradation-aware training removed most of
  the loss. These are single runs at a coarser scale than the Week 2 requirement; the rerun at
  89.8 lp/mm with repeated runs follows in Week 5 (see the
  [correction note](week03_automation/degradation/README.md#correction-09122026)).

## Conventions

- Folders: `weekNN_short_topic`. Figures are captioned "Fig. WN-K" as in the weekly logs.
- Every formula in code carries a reference to the README of its week.
- Design choices are marked ASSUMPTION in code and listed in each week's README.
- Corrections to earlier weeks are added as dated notes, not silent edits.

## References

1. K. Nolte, F. G. Sauer, J. Baumbach, P. Kollmannsberger, C. Lins, R. Lühken, Robust mosquito
   species identification from diverse body and wing images using deep learning,
   *Parasites & Vectors* 17, 372 (2024). doi:10.1186/s13071-024-06459-3
2. K. Nolte, E. Agboli, et al., Comprehensive mosquito wing image repository for advancing
   research on geometric morphometric- and AI-based identification, *Scientific Data* 12, 715
   (2025). doi:10.1038/s41597-025-05043-3
3. Challenge 1: AI-Based Mosquito Classification, course challenge description, Frugal
   Photonics for Global Health, Friedrich Schiller University Jena (2026).
