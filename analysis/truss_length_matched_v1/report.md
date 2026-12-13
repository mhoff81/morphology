# Paper-3 TRUSS Length-Matched Comparison V1

Read-only asset-level observational analysis of the frozen 238-bridge corrected OCV population.

**Final status:** `DONE`

**Canonical result SHA-256:** `bc8d54bd7c827ff0448f5bcd853755772e3081051976cd7783b06dfb91f15123`

## Inputs and integrity

- Population canonical: `55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5`
- R1 canonical: `90cd0d0dcc035d579834c589b026c7ca87a09d7f7a1875e5b8b9643903c75ae2`
- R2 canonical: `e0f9c5a8d053a2d727abfd2ade710bb877283c4523f5089f76116f14c75ee2a8`
- R3 canonical: `8cd54184a542119554306f0f8228bd88e235161dd9573dd60fe5decfecc5bd86`
- Asset dimension audit canonical: `0dcca2a06e6baacedffa4befbe8bf0e82005322056df55ee647b371b916d1606`
- Morphology identifiability canonical: `ed0acbd6fca505915f46c0f3be3ac3f3f24c99a86f37a4885c988dbecbb4f18d`
- Historical analysis: `52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d`
- Registered additive directory: `data/analysis/truss_length_matched_v1` (True)
- Assets accounted for: 238
- Assets with spatial OCV: 220
- Assets without spatial OCV: 18
- TRUSS assets: 50
- Qualified observations: 6832 (AVAILABLE 3558, PARTIALLY_AVAILABLE 3274)

Primary statistical unit: asset. Repeated SAR observations were never treated as independent bridges. No OCV value was recomputed.

## Documented-length distributions

| Class | n | Min | Q1 | Median | Q3 | Max | Mean | SD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| ARCH | 50 | 4.0 | 5.2 | 8.0 | 38.1 | 206.0 | 31.9 | 47.1 |
| BEAM | 16 | 8.0 | 16.8 | 22.0 | 34.5 | 62.0 | 25.9 | 15.0 |
| BOX_GIRDER | 22 | 13.0 | 44.0 | 237.0 | 806.5 | 1641.0 | 520.8 | 585.1 |
| FRAME | 50 | 3.0 | 4.0 | 6.5 | 12.8 | 180.0 | 12.2 | 25.1 |
| PLATE_GIRDER | 50 | 1.0 | 6.0 | 8.0 | 13.5 | 91.0 | 11.9 | 13.3 |
| TRUSS | 50 | 15.0 | 30.0 | 49.5 | 76.0 | 296.0 | 69.5 | 61.1 |

Documented DB InfraGO length is the primary definition. Geometry centerline length is a separate sensitivity diagnostic and is not substituted.

## Morphology length comparisons

| Comparison | Median ratio TRUSS/other | 95% CI | Median difference (m) | Overlap coefficient | KS | Direction |
|---|---:|---|---:|---:|---:|---|
| TRUSS|FRAME | 7.615 | [5.167, 11.900] | 43.0 | 0.120 | 0.880 | LONGER |
| TRUSS|PLATE_GIRDER | 6.188 | [4.000, 8.692] | 41.5 | 0.080 | 0.920 | LONGER |
| TRUSS|ARCH | 6.188 | [3.125, 8.784] | 41.5 | 0.280 | 0.660 | LONGER |
| TRUSS|BEAM | 2.250 | [1.297, 3.500] | 27.5 | 0.407 | 0.480 | LONGER |
| TRUSS|BOX_GIRDER | 0.209 | [0.063, 0.837] | -187.5 | 0.449 | 0.500 | SHORTER |

TRUSS is systematically longer than FRAME, PLATE_GIRDER, ARCH and BEAM, and systematically shorter than BOX_GIRDER. These are descriptive length differences, not morphology effects.

## Common support

Central common support is the intersection of the observed 10th-90th percentile documented-length intervals. The interquartile and full observed-range intersections are reported alongside it.

| Comparison | Central support (m) | Central TRUSS n | Central other n | Observed-range TRUSS/other n | OVL | IQR overlap (m) | Status | Reason |
|---|---|---:|---:|---:|---:|---|---|---|
| TRUSS|FRAME | none | 0 | 0 | 47/10 | 0.120 | none | NOT_IDENTIFIABLE | NO_CENTRAL_80_OVERLAP |
| TRUSS|PLATE_GIRDER | none | 0 | 0 | 40/9 | 0.080 | none | NOT_IDENTIFIABLE | NO_CENTRAL_80_OVERLAP |
| TRUSS|ARCH | 23.0-94.1 | 38 | 11 | 47/17 | 0.280 | 30.0-38.1 | IDENTIFIABLE |  |
| TRUSS|BEAM | 23.0-42.0 | 21 | 7 | 31/13 | 0.407 | 30.0-34.5 | IDENTIFIABLE |  |
| TRUSS|BOX_GIRDER | 29.3-151.2 | 33 | 8 | 48/10 | 0.449 | 44.0-76.0 | IDENTIFIABLE |  |

FRAME and PLATE_GIRDER do have observed-range overlap (FRAME 15.0-180.0 m with 47 TRUSS and 10 FRAME model-eligible assets; PLATE_GIRDER 15.0-91.0 m with 40 TRUSS and 9 PLATE_GIRDER model-eligible assets), but their central 80% intervals do not overlap. Minimum/maximum overlap alone is therefore not treated as common support. The stricter R3 interquartile rule leaves only narrow intersections for ARCH (30.0-38.1 m), BEAM (30.0-34.5 m) and BOX_GIRDER (44.0-76.0 m), too thin for five matched pairs in R3. The central 80% rule used here is a pre-specified robust alternative and is reported with the overlap coefficient and matched-pair counts.

Within the unmatched central support, incidence angle is strongly imbalanced: standardized mean differences are -1.39 (ARCH), -1.09 (BEAM) and -0.60 (BOX_GIRDER), with TRUSS concentrated in lower-incidence ASCENDING tracks. This is why the primary matching adds an incidence caliper and exact orbit direction.

## Matching

Matching used documented log length as the primary distance (caliper 0.3424), exact orbit direction, and a secondary incidence caliper of 1.593 degrees. One-to-one optimal assignment was used; no comparison asset was reused within a pairwise comparison and no OCV value entered the matching.

| Comparison | Primary pairs | Sensitivity pairs (no incidence caliper) | Length SMD | Incidence SMD | Orbit composition | Geometry confounder |
|---|---:|---:|---:|---:|---|---|
| TRUSS|FRAME | 0 | 0 | NA | NA | {} | None |
| TRUSS|PLATE_GIRDER | 0 | 0 | NA | NA | {} | None |
| TRUSS|ARCH | 9 | 10 | 0.10 | 0.04 | {'ASCENDING': 7, 'DESCENDING': 2} | False |
| TRUSS|BEAM | 5 | 6 | 0.09 | 0.03 | {'ASCENDING': 4, 'DESCENDING': 1} | True |
| TRUSS|BOX_GIRDER | 5 | 7 | 0.08 | -0.00 | {'ASCENDING': 3, 'DESCENDING': 2} | False |

Effective primary samples are small: ARCH 9, BEAM 5 and BOX_GIRDER 5 pairs. FRAME and PLATE_GIRDER have no primary pairs. BEAM has only one DESCENDING pair, so its matched sample is predominantly ASCENDING. Each asset is used at most once within a comparison; a TRUSS asset may appear in more than one pairwise comparison, and pairs are never pooled across comparisons.

## Matched OCV comparison

| Comparison | Metric | n | Median diff (TRUSS-other) | 95% CI | Wilcoxon p | Global Bonferroni p |
|---|---|---:|---:|---|---:|---:|
| TRUSS|ARCH | A | 9 | 0.000 | [-3.000, 1.000] | 0.8125 | 1.0000 |
| TRUSS|ARCH | D | 9 | 0.000 | [-0.382, 0.167] | 0.7422 | 1.0000 |
| TRUSS|ARCH | F | 9 | 0.000 | [-1.000, 0.500] | 0.5000 | 1.0000 |
| TRUSS|ARCH | S | 9 | 0.067 | [-0.597, 0.957] | 0.5781 | 1.0000 |
| TRUSS|BEAM | A | 5 | 1.000 | [0.000, 2.000] | 0.2500 | 1.0000 |
| TRUSS|BEAM | D | 5 | -0.250 | [-0.375, -0.083] | 0.0625 | 0.7500 |
| TRUSS|BEAM | F | 5 | 0.000 | [0.000, 1.000] | 0.5000 | 1.0000 |
| TRUSS|BEAM | S | 5 | 0.149 | [-0.207, 2.000] | 0.3750 | 1.0000 |
| TRUSS|BOX_GIRDER | A | 5 | -1.000 | [-10.000, 1.000] | 0.7500 | 1.0000 |
| TRUSS|BOX_GIRDER | D | 5 | 0.083 | [-0.021, 0.333] | 0.2500 | 1.0000 |
| TRUSS|BOX_GIRDER | F | 5 | 0.000 | [-2.000, 1.000] | 1.0000 | 1.0000 |
| TRUSS|BOX_GIRDER | S | 5 | 0.215 | [-1.881, 1.160] | 0.8125 | 1.0000 |

No matched A/D/F/S difference survives the global Bonferroni correction. Most matched median differences are zero. This is absence of evidence for a difference, not evidence of equivalence.

## Length-adjusted comparison

MODEL L = OCV ~ log(documented length). MODEL LM = MODEL L + incidence + orbit + morphology. Outcomes use the frozen R3 transforms (A, F, S log; D arcsine square-root).

| Metric | L R² | TRUSS coefficient vs ARCH | 95% CI | p | Morphology partial R² (beyond geometry) | Morphology p | Classification |
|---|---:|---:|---|---:|---:|---:|---|
| A | 0.403 | -0.004 | [-0.212, 0.204] | 0.9694 | 0.018 | 0.5649 | LENGTH_ASSOCIATION |
| D | 0.435 | -0.099 | [-0.260, 0.063] | 0.2327 | 0.066 | 0.0132 | LENGTH_ASSOCIATION |
| F | 0.273 | -0.197 | [-0.368, -0.026] | 0.0252 | 0.037 | 0.1564 | LENGTH_ASSOCIATION |
| S | 0.390 | 0.012 | [-0.276, 0.301] | 0.9325 | 0.025 | 0.3794 | LENGTH_ASSOCIATION |

No morphology block survives the four-metric Bonferroni threshold. D is nominally associated beyond geometry (p=0.0132, Bonferroni p=0.0529). The classification is LENGTH_ASSOCIATION for all four metrics.

Common-support regressions (length + incidence + orbit + TRUSS dummy) are estimable only for ARCH, BEAM and BOX_GIRDER. No TRUSS coefficient is Bonferroni significant; the smallest is BEAM D (p=0.040, uncorrected).

## TRUSS versus FRAME

- TRUSS median: 49.5 m
- FRAME median: 6.5 m
- Median ratio TRUSS/FRAME: 7.615
- Central common-support interval: `none`
- Observed-range interval: `[15.0, 180.0]` (TRUSS/FRAME comparable assets: 47/10)
- Central-support comparable assets: TRUSS 0, FRAME 0
- Matched pairs: 0
- Result: `NOT_IDENTIFIABLE`
- Inference status: `NOT_IDENTIFIABLE`

FRAME is concentrated at short lengths and TRUSS at longer lengths. The central 80% intervals do not overlap, so no length-matched TRUSS-FRAME OCV comparison is identifiable. Equivalence is not inferred.

## TRUSS versus BOX_GIRDER

- TRUSS median: 49.5 m
- BOX_GIRDER median: 237.0 m
- Median ratio TRUSS/BOX_GIRDER: 0.209
- Central common-support interval: `[29.3, 151.20000000000002]`
- Observed-range interval: `[15.0, 296.0]` (TRUSS/BOX_GIRDER comparable assets: 48/10)
- Matched pairs: 5
- Result: `IDENTIFIABLE`
- Inference status: `INCONCLUSIVE`
- Evidence strength: `LIMITED`

BOX_GIRDER is longer than TRUSS overall, but the central 80% intervals overlap in the 29.3-151.2 m region. Five geometry-matched pairs are available. No matched A/D/F/S difference survives correction. This is a limited matched comparison, not proof of similarity.

## Hypothesis assessment

| Hypothesis | Status | Statement |
|---|---|---|
| H0 | SUPPORTED | Apparent TRUSS observability differences are largely associated with bridge length. |
| H1 | NOT_SUPPORTED | TRUSS retains distinguishable spatial OCV characteristics after length matching. |
| H2 | INCONCLUSIVE | Observed differences are additionally associated with SAR observation geometry. |
| H3 | SUPPORTED | Insufficient common support prevents reliable morphology comparison. |

## Answers to the final questions

1. **What is the median TRUSS bridge length?** 49.5 m (mean 69.5 m, SD 61.1 m, range 15.0-296.0 m).
2. **Are TRUSS bridges longer than FRAME?** Yes. Median ratio 7.615 (95% CI 5.167-11.900). The distributions have no central common support, so the length advantage cannot be separated from the FRAME comparison.
3. **Are TRUSS bridges longer than BOX_GIRDER?** No. BOX_GIRDER is longer overall (TRUSS/BOX ratio 0.209; BOX median 237.0 m; TRUSS median 49.5 m). The central 80% intervals overlap only in a restricted window.
4. **How many length-matched pairs exist?** Primary geometry-matched pairs: ARCH 9, BEAM 5, BOX_GIRDER 5; FRAME 0, PLATE_GIRDER 0. Total 19.
5. **Is observation geometry balanced?** For ARCH and BOX_GIRDER the length and incidence standardized differences are small; orbit is exact-matched within pairs but the samples are ASCENDING-weighted (ARCH 7/2, BOX 3/2). For BEAM the orbit composition is 4/1, so geometry remains a confounder. FRAME and PLATE_GIRDER have no matched pairs.
6. **Do A, D, F or S differ after matching?** No matched metric survives the global Bonferroni correction. The smallest nominal matched signal is BEAM D (median difference -0.25, 95% CI -0.375 to -0.083, p=0.0625, global Bonferroni p=0.75); its interval excludes zero nominally, but the result rests on five geometry-matched pairs and does not survive correction. All other matched median differences are close to zero with confidence intervals including zero. The BEAM and BOX_GIRDER comparisons are therefore limited/inconclusive, not evidence of equivalence or similarity.
7. **Does morphology retain an association beyond bridge length?** No morphology block survives correction after length, incidence and orbit. D is nominally associated beyond geometry (p=0.0132, Bonferroni p=0.0529), but the classification remains LENGTH_ASSOCIATION. Common-support regressions show no corrected TRUSS coefficient.
8. **Which comparisons are not identifiable?** TRUSS vs FRAME and TRUSS vs PLATE_GIRDER are not identifiable because their central 80% length intervals do not overlap. TRUSS vs BEAM and TRUSS vs BOX_GIRDER are identifiable only with five geometry-matched pairs; they are limited, not strong, comparisons.
9. **Are previous R1-R3 interpretations supported or qualified?** R1/R2 descriptive TRUSS differences are qualified by the strong length confound. R3's finding that length dominates is supported. R3's interquartile length-matching rule declared every TRUSS pair not identifiable; under a robust central-80% rule ARCH, BEAM and BOX_GIRDER become limited matched comparisons, while FRAME and PLATE_GIRDER remain not identifiable. R2's TRUSS-BOX OCV similarity is consistent with the matched null result but is not proof of similarity.
10. **What does this imply for R4 and R5?** R4/R5 need length-stratified or deliberately length-overlapping TRUSS-FRAME sampling, larger matched samples, within-asset or multi-geometry designs, and independent height/width measurements. They should not claim a TRUSS-FRAME OCV contrast from this population. Pre-registered common-support and caliper rules should be carried forward.

## Scientific limitations

- Observational associations only; no causal claim.
- Small matched samples (ARCH 9, BEAM 5, BOX 5) and wide confidence intervals.
- FRAME and PLATE_GIRDER are not identifiable in the observed length range.
- BEAM matched pairs are predominantly ASCENDING (4/1), so orbit generalization is limited.
- Eighteen assets have no qualified spatial OCV and are not imputed.
- No structural condition, damage or health inference is made. Higher OCV is not interpreted as better structural health.
- Documented length is the primary definition; geometry length is a sensitivity diagnostic only.

## Validation and freeze boundary

- Validation status: `PASS`; 25 checks, 0 failed.
- Freeze boundary status: `PASS`.
- Historical analysis SHA-256: `52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d` (expected `52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d`).
- Registered additive directories: r1_observability_coverage_v1, r2_ocv_signatures_v1, morphology_identifiability_v1, asset_dimension_audit_v1, r3_morphology_geometry_v1, truss_length_matched_v1.
- No frozen artifact was modified; no OCV was recomputed.

## Figures

- `figures/fig01_length_by_morphology.svg`
- `figures/fig02_truss_length_distribution.svg`
- `figures/fig03_truss_frame_length_overlap.svg`
- `figures/fig04_truss_box_girder_length_overlap.svg`
- `figures/fig05_common_support_counts.svg`
- `figures/fig06_length_matching_balance.svg`
- `figures/fig07_matched_A.svg`
- `figures/fig08_matched_D.svg`
- `figures/fig09_matched_F.svg`
- `figures/fig10_matched_S.svg`
- `figures/fig11_adjusted_morphology_effects.svg`
- `figures/fig12_evidence_summary.svg`

## Canonical result

- Canonical result SHA-256: `bc8d54bd7c827ff0448f5bcd853755772e3081051976cd7783b06dfb91f15123`
