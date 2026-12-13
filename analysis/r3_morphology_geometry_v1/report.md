# PAPER3 R3 Morphology x Geometry Interaction V1

Read-only asset-level observational analysis of the frozen 238-bridge corrected OCV population.

**Final status:** `DONE`

## Integrity and population

- Population canonical: `55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5`
- R1 canonical: `90cd0d0dcc035d579834c589b026c7ca87a09d7f7a1875e5b8b9643903c75ae2`
- R2 canonical: `e0f9c5a8d053a2d727abfd2ade710bb877283c4523f5089f76116f14c75ee2a8`
- Dimension audit canonical: `0dcca2a06e6baacedffa4befbe8bf0e82005322056df55ee647b371b916d1606`
- Historical analysis: `52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d`
- Assets accounted for: 238
- Assets with spatial OCV in primary models: 220
- Assets without spatial OCV: 18
- Qualified observations: 6832 (AVAILABLE 3558, PARTIALLY_AVAILABLE 3274)
- Assets with full OCV: 186

Primary statistical unit: asset. Repeated observations were never treated as independent bridges.

## Model sequence

| Metric | transform | G0 R² | G1 R² | G2 R² | G1-G0 p | G2-G1 p |
|---|---|---:|---:|---:|---:|---:|
| A | log | 0.403 | 0.405 | 0.416 | 0.6825 | 0.5649 |
| D | asin_sqrt | 0.435 | 0.436 | 0.473 | 0.8085 | 0.0132 |
| F | log | 0.273 | 0.276 | 0.303 | 0.6288 | 0.1564 |
| S | log | 0.390 | 0.390 | 0.405 | 0.9609 | 0.3794 |

G0 = log documented length; G1 adds incidence and orbit; G2 adds morphology. Outcomes were transformed for modelling only; canonical raw values are preserved.

## Length effects

| Metric | raw R² | transformed R² | coefficient per log L | direction |
|---|---:|---:|---:|---|
| A | 0.241 | 0.403 | 0.2534 | positive |
| D | 0.424 | 0.435 | -0.1920 | negative |
| F | 0.184 | 0.273 | 0.1627 | positive |
| S | 0.175 | 0.390 | 0.3161 | positive |

Raw length-only R² values reproduce R2 exactly (A=0.240710, D=0.424402, F=0.183820, S=0.174546).

Length direction is consistent within morphology classes: A, F and S are positive and D is negative. F shows evidence of nonlinearity in log length (quadratic p=0.0038); the other metrics do not.

## Geometry effects

| Metric | incidence partial R² | incidence p | orbit partial R² | orbit p | joint G1 p |
|---|---:|---:|---:|---:|---:|
| A | 0.001 | 0.6314 | 0.003 | 0.4037 | 0.6825 |
| D | 0.002 | 0.5516 | 0.001 | 0.6743 | 0.8085 |
| F | 0.001 | 0.6616 | 0.004 | 0.3441 | 0.6288 |
| S | 0.000 | 0.8557 | 0.000 | 0.7964 | 0.9609 |

## Morphology adjustment

| Metric | G2-G1 partial R² | p | Bonferroni p | attenuation |
|---|---:|---:|---:|---:|
| A | 0.018 | 0.5649 | 1.0000 | 92.4% |
| D | 0.066 | 0.0132 | 0.0529 | 75.6% |
| F | 0.037 | 0.1564 | 0.6255 | 67.7% |
| S | 0.025 | 0.3794 | 1.0000 | 87.9% |

## Interaction identifiability

Interaction identifiability: `ESTABLISHED_FOR_G3_AND_G4`.
- G3 gate: ESTABLISHED_FOR_OBSERVATIONAL_INTERACTION_MODEL
- G4 gate: ESTABLISHED_FOR_OBSERVATIONAL_INTERACTION_MODEL
- Minimum orbit cell: 4
- Pairwise incidence IQR overlaps: 15/15

G3 partial R² and Bonferroni p:

| Metric | partial R² | p | Bonferroni p |
|---|---:|---:|---:|
| A | 0.025 | 0.3795 | 1.0000 |
| D | 0.043 | 0.1032 | 0.4128 |
| F | 0.022 | 0.4655 | 1.0000 |
| S | 0.043 | 0.1080 | 0.4318 |

G4 partial R² and Bonferroni p:

| Metric | partial R² | p | Bonferroni p |
|---|---:|---:|---:|
| A | 0.072 | 0.0082 | 0.0328 |
| D | 0.105 | 0.0003 | 0.0014 |
| F | 0.068 | 0.0119 | 0.0475 |
| S | 0.123 | 0.0001 | 0.0002 |

BEAM has only four DESCENDING assets, so its class x orbit coefficient is the least stable. The interaction terms are between-asset observational associations. No within-asset geometry change exists.

## Small-bridge sensitivity

| Subset | n | ARCH | BEAM | BOX_GIRDER | FRAME | PLATE_GIRDER | TRUSS |
|---|---:|---:|---:|---:|---:|---:|---:|
| S0_all | 220 | 47 | 16 | 20 | 45 | 44 | 48 |
| S1_length_ge_20m | 104 | 17 | 9 | 19 | 5 | 7 | 47 |
| S2_length_ge_50m | 50 | 10 | 1 | 14 | 1 | 1 | 23 |

S1 and S2 class-specific morphology comparisons are marked unavailable where a class falls below ten assets. G2 fits in those subsets are shown only for model-stability context and are not used for class-effect claims. Classes were not merged.

## Length-matched comparison

Global status: `IDENTIFIABLE_FOR_SOME_PAIRS`. Comparable pairs: ARCH|FRAME, ARCH|PLATE_GIRDER, FRAME|PLATE_GIRDER.
Nominal matched differences: ARCH|PLATE_GIRDER A p=0.0131. No matched comparison survives multiplicity correction; most matched median differences are zero.

## Availability selection

- Qualified spatial OCV: 220/238
- Missing spatial OCV: 18/238
- Full OCV: 186/238
The primary OCV results apply to the 220 assets with qualified spatial OCV. No missing-data correction was applied.
Descriptively, assets shorter than 20 m have lower full OCV availability. In the class-adjusted logistic model the log-length odds ratio is 0.63 (95% CI 0.41-0.97); the descriptive and adjusted estimands differ because length is confounded with morphology.

## Multivariate assessment

- Length-only multivariate R²: 0.375
- Geometry increment: 0.003
- Morphology increment: 0.036
- Unexplained fraction (G2): 0.601
- Morphology permutation p: 0.1518

## Hypothesis assessment

| Hypothesis | Status | Classification |
|---|---|---|
| R3-H0 | SUPPORTED | ADJUSTED_ASSOCIATION |
| R3-H1 | INCONCLUSIVE | NO_ESTABLISHED_ASSOCIATION |
| R3-H2 | NOT_SUPPORTED | NO_ESTABLISHED_ASSOCIATION |
| R3-H3 | NOT_SUPPORTED | NO_ESTABLISHED_ASSOCIATION |
| R3-H4 | SUPPORTED | ADJUSTED_ASSOCIATION |
| R3-H5 | SUPPORTED | DESCRIPTIVE_ASSOCIATION |

## Answers to the final questions

1. **How much spatial OCV variation is associated with bridge length?** Raw length-only R² is 0.241 for A, 0.424 for D, 0.184 for F and 0.175 for S. On the documented model transforms the corresponding R² values are 0.403, 0.435, 0.273 and 0.390.
2. **How much additional variation is associated with incidence angle?** Incidence-only partial R² ranges from 0.000 to 0.002; no metric survives four-metric Bonferroni correction.
3. **How much additional variation is associated with orbit direction?** Orbit-only partial R² ranges from 0.000 to 0.004; no metric survives four-metric Bonferroni correction.
4. **Does morphology retain an association after adjusting for length and geometry?** Nominal G2-G1 association is present for D only (p=0.0132, Bonferroni p=0.0529). No metric survives the four-metric Bonferroni threshold, so the adjusted morphology association is INCONCLUSIVE.
5. **Which OCV dimensions retain the strongest adjusted morphology effects?** D has the largest nominal adjusted morphology partial R² (0.066); A, F and S are weaker and non-significant after correction.
6. **Are morphology x geometry interactions statistically identifiable?** Interaction identifiability is `ESTABLISHED_FOR_G3_AND_G4`. G4 (morphology x orbit) is identifiable and significant for A, D, F and S after Bonferroni correction; G3 (morphology x incidence) is identifiable but not significant.
7. **Are results stable when bridges shorter than 20 m are excluded?** S1 retains 104 assets. G0/G1 remain estimable. Class-specific morphology comparisons are unavailable because BEAM (9), FRAME (5) and PLATE_GIRDER (7) fall below ten assets; classes were not merged. Length remains dominant.
8. **Are results stable when bridges shorter than 50 m are excluded?** S2 retains 50 assets. BEAM, FRAME and PLATE_GIRDER each retain one asset, so class-specific morphology comparisons are unavailable; only the length/geometry models are stable. Classes were not merged.
9. **Are morphology classes comparable within overlapping length ranges?** Global status: `IDENTIFIABLE_FOR_SOME_PAIRS`. Comparable pairs: ARCH|FRAME, ARCH|PLATE_GIRDER, FRAME|PLATE_GIRDER. No common interquartile length support exists across all six classes.
10. **How does unequal OCV availability affect the findings?** 18/238 assets have no qualified spatial OCV and 52/238 have no full OCV. Descriptively, small bridges have lower echo qualification and full OCV availability. In the class-adjusted full-OCV logistic model, log length has odds ratio 0.63 and DESCENDING orbit 0.37; qualified spatial OCV shows no strong adjusted selection. Primary results apply to the 220 assets with qualified spatial OCV; no missing-data correction was applied.
11. **Does N_sample add useful diagnostic information beyond raw length?** N_sample is a sampling proxy, not effective resolution. It is highly collinear with length; any incremental association is reported only as a secondary sensitivity and does not redefine the primary model.
12. **How much multivariate OCV variation remains unexplained?** With G2, the unexplained multivariate fraction is 0.601. Geometry adds 0.003 and morphology adds 0.036.
13. **Which conclusions are robust?** Length is robustly associated with all four spatial OCV metrics. Incidence and orbit add little after length. Morphology x orbit interactions are statistically supported in this population but remain observational and between-asset. Small-bridge availability differences are robust descriptive findings.
14. **Which conclusions are exploratory?** Adjusted morphology associations, incidence/orbit increments, small-bridge OCV differences, length-matched class differences, and secondary geometry sensitivity results are exploratory.
15. **What should R4 and R5 investigate?** R4 should test within-asset or multi-geometry designs, independent height/width measurements, and acquisition-stratified replication. R5 should test whether the morphology x orbit interaction replicates in an independent population and whether availability selection can be modelled with external acquisition-opportunity data.

## Validation

Validation status: `PASS`; 30 checks, 0 failed.

## Canonical result

- Canonical result SHA-256: `8cd54184a542119554306f0f8228bd88e235161dd9573dd60fe5decfecc5bd86`
