# PAPER3 R2 Morphology OCV Signatures V1

Read-only analysis of the frozen 238-bridge corrected OCV population.

## Integrity and populations

- Population canonical SHA-256: `55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5`
- R1 canonical SHA-256: `90cd0d0dcc035d579834c589b026c7ca87a09d7f7a1875e5b8b9643903c75ae2`
- Population A (all observations): 25887
- Population B (qualified OCV): 6832 (3558 AVAILABLE + 3274 PARTIALLY_AVAILABLE)
- Population C (full OCV): 3558
- Complete-case six-dimensional assets: 186

Metric eligibility: A, D, F, S and gamma2 are present in Population B; P is present only in Population C (exact compatible persistence series). Missing values are never imputed as zero.

## Answers to the final questions

1. **Do OCV dimensions differ across morphology classes?** Yes, descriptively; see the univariate and permutation results below. Differences are associations, not causal effects.
2. **Which dimensions show the strongest differences?** D (epsilon2=0.293), S (epsilon2=0.262), A (epsilon2=0.261).
3. **How large is within-class variability?** See `variance_decomposition.json`; ICC is the between-asset share of total variance. Within-asset variation is reported separately and is not interpreted as structural change.
4. **How large is between-class variability?** Multivariate PERMANOVA R2 = 0.130, p = 0.000. Separation label: MODERATE_DESCRIPTIVE_SEPARATION.
5. **Are multivariate signatures distinguishable?** MODERATE_DESCRIPTIVE_SEPARATION; mean silhouette = -0.217. The negative silhouette indicates substantial individual-level overlap, so this is centroid-level descriptive separation, not a classifier.
6. **Are differences robust after accounting for observation geometry?** A=GEOMETRY_ADJUSTED_ASSOCIATION, D=UNADJUSTED_ASSOCIATION, F=GEOMETRY_ADJUSTED_ASSOCIATION, S=GEOMETRY_ADJUSTED_ASSOCIATION, P=INCONCLUSIVE, gamma2=UNADJUSTED_ASSOCIATION.
7. **Does bridge length explain substantial OCV variation?** A: length-only R2=0.241, D: length-only R2=0.424, F: length-only R2=0.184, S: length-only R2=0.175, P: length-only R2=0.155, gamma2: length-only R2=0.048.
8. **Does unequal availability affect the results?** Complete-case retention varies by class; 0/20 complete-case-vs-qualified-only comparisons and 11/36 high-vs-low availability comparisons have p<0.05 (exploratory). BOX_GIRDER full-OCV retention is 9/22 versus TRUSS 48/50, so complete six-dimensional comparisons are selection-limited.
9. **Are TRUSS and BOX_GIRDER distinguishable despite similar qualification rates?** Full-OCV representation: TRUSS 48/50, BOX_GIRDER 9/22. Multivariate energy distance = 1.103; two-class PERMANOVA R2 = 0.028, p = 0.166. No per-metric comparison survives Bonferroni correction; the small BOX_GIRDER complete-case subset limits inference.
10. **Which findings are robust?** The clearest associations are A, F and S, which remain associated after geometry adjustment; D and gamma2 are unadjusted associations that attenuate after adjustment. All are observational.
11. **Which findings remain exploratory?** Everything here is exploratory: geometry adjustment is descriptive, small classes are underpowered, and availability selection is present.
12. **What does R2 imply for R3?** R3 should model morphology x geometry interactions explicitly, include bridge length and support geometry, preserve asset clustering, and treat availability as a selection factor rather than a random missingness process.
13. **What does R2 imply for trajectory modelling?** ARCH, BEAM, BOX_GIRDER, FRAME, PLATE_GIRDER, TRUSS have at least five complete-case assets; trajectory modelling must condition on geometry and availability, and BOX_GIRDER trajectory inference is especially limited.

## Class signatures (equal-asset-weighted medians)

| Metric | Class | n assets | n obs | Median | IQR | Missingness |
|---|---|---:|---:|---:|---:|---:|
| A | ARCH | 47 | 1537 | 2.500 | 1.000 | 6.0% |
| A | BEAM | 16 | 552 | 3.000 | 1.000 | 0.0% |
| A | BOX_GIRDER | 20 | 896 | 4.000 | 4.250 | 9.1% |
| A | FRAME | 45 | 973 | 2.000 | 1.000 | 10.0% |
| A | PLATE_GIRDER | 44 | 943 | 2.000 | 1.000 | 12.0% |
| A | TRUSS | 48 | 1931 | 4.000 | 1.000 | 4.0% |
| D | ARCH | 47 | 1537 | 1.000 | 0.250 | 6.0% |
| D | BEAM | 16 | 552 | 1.000 | 0.167 | 0.0% |
| D | BOX_GIRDER | 20 | 896 | 0.750 | 0.329 | 9.1% |
| D | FRAME | 45 | 973 | 1.000 | 0.167 | 10.0% |
| D | PLATE_GIRDER | 44 | 943 | 1.000 | 0.000 | 12.0% |
| D | TRUSS | 48 | 1931 | 0.729 | 0.271 | 4.0% |
| F | ARCH | 47 | 1537 | 1.000 | 0.000 | 6.0% |
| F | BEAM | 16 | 552 | 1.000 | 0.000 | 0.0% |
| F | BOX_GIRDER | 20 | 896 | 1.000 | 0.750 | 9.1% |
| F | FRAME | 45 | 973 | 1.000 | 0.000 | 10.0% |
| F | PLATE_GIRDER | 44 | 943 | 1.000 | 0.000 | 12.0% |
| F | TRUSS | 48 | 1931 | 1.000 | 0.000 | 4.0% |
| S | ARCH | 47 | 1537 | 0.500 | 0.170 | 6.0% |
| S | BEAM | 16 | 552 | 0.500 | 0.207 | 0.0% |
| S | BOX_GIRDER | 20 | 896 | 0.746 | 1.559 | 9.1% |
| S | FRAME | 45 | 973 | 0.500 | 0.000 | 10.0% |
| S | PLATE_GIRDER | 44 | 943 | 0.500 | 0.000 | 12.0% |
| S | TRUSS | 48 | 1931 | 0.947 | 1.224 | 4.0% |
| P | ARCH | 41 | 797 | 0.149 | 0.094 | 18.0% |
| P | BEAM | 16 | 253 | 0.161 | 0.037 | 0.0% |
| P | BOX_GIRDER | 9 | 286 | 0.101 | 0.051 | 59.1% |
| P | FRAME | 38 | 668 | 0.164 | 0.082 | 24.0% |
| P | PLATE_GIRDER | 34 | 558 | 0.172 | 0.049 | 32.0% |
| P | TRUSS | 48 | 996 | 0.129 | 0.108 | 4.0% |
| gamma2 | ARCH | 47 | 1537 | 0.596 | 0.666 | 6.0% |
| gamma2 | BEAM | 16 | 552 | 0.846 | 0.258 | 0.0% |
| gamma2 | BOX_GIRDER | 20 | 896 | 0.197 | 0.460 | 9.1% |
| gamma2 | FRAME | 45 | 973 | 0.584 | 0.449 | 10.0% |
| gamma2 | PLATE_GIRDER | 44 | 943 | 0.425 | 0.528 | 12.0% |
| gamma2 | TRUSS | 48 | 1931 | 0.445 | 0.631 | 4.0% |

### Size and support context for A and F

A and F are raw cell counts and are sensitive to bridge size and support area. They are reported with median bridge length and median eligible support cells; the geometry-adjusted models include log length and log support cells as covariates.

| Class | Median length (m) | Median support cells | Median A | Median F |
|---|---:|---:|---:|---:|
| ARCH | 8.0 | 25.0 | 2.500 | 1.000 |
| BEAM | 22.0 | 35.0 | 3.000 | 1.000 |
| BOX_GIRDER | 99.0 | 59.0 | 4.000 | 1.000 |
| FRAME | 6.0 | 25.0 | 2.000 | 1.000 |
| PLATE_GIRDER | 8.0 | 25.0 | 2.000 | 1.000 |
| TRUSS | 46.5 | 65.0 | 4.000 | 1.000 |

## Multivariate separation

- Raw PERMANOVA: R2=0.130, p=0.000, pseudo-F=5.388
- Geometry-adjusted PERMANOVA: R2=0.048, p=0.046, pseudo-F=1.812
- Silhouette (descriptive): -0.217

## Limitations

- Observational design; morphology is confounded with acquisition geometry and bridge length.
- One observation-geometry group per asset; geometry cannot be separated from the asset variance component.
- Small classes (BEAM 16, BOX_GIRDER 22) limit adjusted inference.
- P is available only with exact compatible persistence; partial availability is not imputed.
- No structural condition, damage, or causal physical mechanism is inferred.

## Outputs

All artifacts are in `data/analysis/r2_ocv_signatures_v1/`; see `manifest.json` for hashes and `validation.json` for checks.
