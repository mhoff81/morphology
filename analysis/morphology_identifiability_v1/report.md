# PAPER3 Morphology Identifiability V1

Supervised, asset-level, leak-free experiment on the frozen 238-bridge population. This is a research experiment, not a production morphology classifier.

## Eligibility

- Assets: 238
- Complete A/F/S/D feature vectors: 220
- Assets without complete spatial vectors: 18
- P and gamma2 were not used as primary predictors.

## Model performance (out-of-fold, asset-level)

| Model | Balanced accuracy | Macro-F1 | Top-2 | Log loss | ECE |
|---|---:|---:|---:|---:|---:|
| M0 | 16.4% | 9.0% | 43.2% | 1.717 | 0.005 |
| M1 | 47.4% | 43.0% | 71.8% | 1.348 | 0.048 |
| M2 | 28.0% | 20.6% | 49.1% | 1.694 | 0.094 |
| M3 | 48.8% | 44.7% | 71.8% | 1.337 | 0.046 |
| M4 | 24.5% | 22.1% | 53.6% | 1.610 | 0.067 |
| M5 | 50.4% | 46.0% | 72.7% | 1.303 | 0.052 |

M0 = class priors; M1 = geometry + length; M2 = A/F/S/D; M3 = A/F/S/D + geometry + length; M4/M5 = median+IQR sensitivity models.

## Answers to the final questions

1. **How many assets have complete A/F/S/D vectors?** 220 of 238.
2. **OCV-only balanced accuracy (M2):** 28.0%.
3. **Geometry-only balanced accuracy (M1):** 47.4%.
4. **Combined-model balanced accuracy (M3):** 48.8%.
5. **Does OCV outperform the class-prior baseline?** Yes under the predeclared test.
6. **Does OCV add predictive information beyond geometry?** No established incremental value beyond geometry and length.
7. **Most distinguishable classes:** BEAM (recall 81.2%), BOX_GIRDER (recall 70.0%), TRUSS (recall 47.9%).
8. **Most confused classes:** TRUSS|BOX_GIRDER: 13 TRUSS->BOX_GIRDER and 2 BOX_GIRDER->TRUSS; ARCH|FRAME: 14 ARCH->FRAME and 7 FRAME->ARCH; FRAME|PLATE_GIRDER: 17 FRAME->PLATE_GIRDER and 13 PLATE_GIRDER->FRAME.
9. **OCV dimensions contributing most:** removing without_D produced the largest degradation (descriptive; features are correlated).
10. **Are probabilities reasonably calibrated?** M2 ECE=0.094; M3 ECE=0.046. Reliability curves are in the figure and calibration artifact.
11. **Does performance vary with geometry?** ASCENDING: BA 44.5% (n=113); DESCENDING: BA 48.7% (n=107). Cross-direction transfer results are reported separately.
12. **Sensitivity to OCV availability:** 20/22 BOX_GIRDER assets have complete vectors; minimum-observation sensitivity results are in selection_bias_analysis.json.
13. **Is morphology identifiable from the spatial OCV vector?** NOT_ESTABLISHED under the predeclared asset-level, leakage-free evaluation.
14. **What remains unresolved?** Geometry confounding, small-class power, availability selection, and the absence of external validation; no causal or physical mechanism is established.

## Incremental information

- M2 vs M0 balanced-accuracy delta: 0.116, 95% CI [0.071, 0.161]
- M3 vs M1 balanced-accuracy delta: 0.014, 95% CI [-0.014, 0.045]
- Permutation p (M2-M0): 0.010
- Permutation p (M3-M1): 0.129

## Limitations

- Observational design; no causal morphology effect.
- Morphology is confounded with geometry and bridge length.
- One geometry group per asset; geometry transfer is limited.
- Small classes and unequal availability limit inference.
- No external validation cohort.

## Outputs

All artifacts are in `data/analysis/morphology_identifiability_v1/`; see `manifest.json` and `validation.json`.
