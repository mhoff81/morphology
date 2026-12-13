# PAPER3 Asset Dimension Audit V1

Read-only audit of the physical dimensions of the frozen 238-bridge Paper-3 morphology population.

**Final status:** `DONE`

## Integrity

- Population canonical SHA-256: `55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5`
- R1 canonical SHA-256: `90cd0d0dcc035d579834c589b026c7ca87a09d7f7a1875e5b8b9643903c75ae2`
- R2 canonical SHA-256: `e0f9c5a8d053a2d727abfd2ade710bb877283c4523f5089f76116f14c75ee2a8`
- Morphology population SHA-256: `ae8e84a6f441c4d91420ba7b70f848f4e23e281853cac07a0e7fecb87f497141`
- Historical analysis SHA-256: `52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d`
- Assets reconciled: 238; classes: {'ARCH': 50, 'BEAM': 16, 'BOX_GIRDER': 22, 'FRAME': 50, 'PLATE_GIRDER': 50, 'TRUSS': 50}

## Length distribution

| Length definition | n | min | Q1 | median | Q3 | max |
|---|---:|---:|---:|---:|---:|---:|
| Documented (DB InfraGO) | 238 | 1.0 | 7.0 | 15.5 | 42.0 | 1641.0 |
| Geometry centerline | 238 | 0.0 | 4.1 | 12.0 | 32.8 | 1045.2 |

Documented and geometric lengths differ: geometry/document ratio median 0.82, IQR 0.62-0.96; 25 assets have geometry < 0.5x documented and 8 have geometry >= 1.5x documented. Four geometries are degenerate zero-length. Both length definitions are retained; neither is silently replaced.

## Small overpasses

- Documented length < 20 m: 128 / 238 (53.8%).
- Documented length < 50 m: 183 / 238 (76.9%).
- Geometry centerline < 20 m: 153 / 238 (64.3%).
- Geometry centerline < 50 m: 195 / 238 (81.9%).

For documented length < 20 m versus >= 20 m, median echo qualification is 29.7% versus 68.6%, median full OCV availability is 7.8% versus 17.2%, and median assessability is 63.7% versus 65.5%. These are descriptive associations confounded with morphology and acquisition geometry.

The short structures are real population members and were not excluded or reclassified.

## Morphology and dimensions

| Class | n | documented median (m) | geometry median (m) | width available | height available | N_sample median |
|---|---:|---:|---:|---:|---:|---:|
| ARCH | 50 | 8.0 | 4.9 | 0 | 0 | 1.7 |
| BEAM | 16 | 22.0 | 12.2 | 0 | 0 | 3.6 |
| BOX_GIRDER | 22 | 237.0 | 45.3 | 0 | 0 | 6.5 |
| FRAME | 50 | 6.5 | 5.0 | 0 | 0 | 1.2 |
| PLATE_GIRDER | 50 | 8.0 | 5.8 | 0 | 0 | 1.9 |
| TRUSS | 50 | 49.5 | 41.8 | 0 | 0 | 10.8 |

Documented length differs strongly by class (Kruskal-Wallis H=121.383, p=1.5983260763102849e-24, epsilon2=0.502). BOX_GIRDER is the longest class and FRAME/PLATE_GIRDER/ARCH are the shortest. Morphology is therefore strongly length-confounded.

## Width

Verified width: 0/238. WIDTH_STATUS = `UNKNOWN`. No explicit, documented or reliable derived deck width exists; track count and parallel-way inference were not used.

## Height and elevation

Verified H_deck, H_clearance and H_structure: 0/238. Bridge height is `UNKNOWN`. The existing geolocation grid contains terrain `height_m` values, but the nearest grid point is typically kilometres from the asset and the vertical datum is unspecified, so it is not used as bridge height or asset ground elevation. Missing height is not treated as zero.

## Effective SAR resolution

N_L status: `UNAVAILABLE`. The frozen inputs record pixel spacing but no physical range/azimuth resolution. Pixel spacing was not substituted for resolution, so N_L is unavailable for all 238 assets. The diagnostic sampling-element count N_sample has median 2.9 (IQR 1.2-8.6); it is not a count of independent scatterers, qualified echoes, or effective resolution elements. At the recorded sampling spacing the median bridge spans only a few sampling elements, and most of the population is shorter than 20 m, so longitudinal sampling is marginal. True resolution sufficiency cannot be established without resolution metadata.

## Height sensitivity

At a diagnostic 10 m offset, median ground-range displacement is 14.9 m and 238 assets exceed their native support half-width. At 50 m the median is 74.5 m and 238 assets exceed the support half-width. These are scenario diagnostics, not measured bridge heights and not proof of echo attribution.

## Dimensions and OCV

| Metric | R2 stored length-only R2 | Recomputed | Status |
|---|---:|---:|---|
| A | 0.240710 | 0.240710 | PASS |
| D | 0.424402 | 0.424402 | PASS |
| F | 0.183820 | 0.183820 | PASS |
| S | 0.174546 | 0.174546 | PASS |
| P | 0.154727 | 0.154727 | PASS |
| gamma2 | 0.047833 | 0.047833 | PASS |

R2 length-only associations are verified. Length explains substantial variation for A and D, moderate variation for F and S, and little for P and gamma2. Within-class length associations are reported in `dimension_ocv_associations.json`. No R2 result was refit or overwritten.

N_L cannot be tested beyond raw length because effective resolution is unavailable. The diagnostic N_sample adds 0.154 R2 for D and 0.055 for A over log documented length, but N_sample is a sampling proxy and is recommended only for sensitivity models.

## Comparability and identifiability

Common-support status: `NO_COMMON_IQR_SUPPORT`. The six classes do not share a common interquartile length range, so morphology contrasts remain length-confounded.

| Variable | Status | Coverage | Recommended role |
|---|---|---:|---|
| documented_length | IDENTIFIABLE | 100.0% | primary |
| geometry_length | PARTIALLY_IDENTIFIABLE | 98.3% | sensitivity |
| width | NOT_IDENTIFIABLE | 0.0% | additional_measurement |
| height | NOT_IDENTIFIABLE | 0.0% | additional_measurement |
| morphology_class | PARTIALLY_IDENTIFIABLE | 100.0% | primary_with_confounding_caveat |
| sar_incidence | PARTIALLY_IDENTIFIABLE | 100.0% | primary_adjustment |
| orbit_direction | PARTIALLY_IDENTIFIABLE | 100.0% | primary_adjustment |
| support_cells | PARTIALLY_IDENTIFIABLE | 92.4% | sensitivity |
| n_sample | PARTIALLY_IDENTIFIABLE | 98.3% | sensitivity |
| n_effective_resolution | NOT_IDENTIFIABLE | 0.0% | excluded_until_measured |

## Answers to the final questions

1. **What is the length distribution of the 238 bridges?** Documented length median 15.5 m (IQR 7.0-42.0 m, range 1.0-1641.0 m); geometry centerline median 12.0 m (IQR 4.1-32.8 m, range 0.0-1045.2 m).
2. **How many bridges are small overpasses?** 128 have documented length < 20 m and 183 are < 50 m; by geometry centerline the counts are 153 and 195.
3. **Which morphology classes contain the shortest and longest structures?** BOX_GIRDER is the longest class (median documented length 237.0 m); FRAME, PLATE_GIRDER and ARCH contain the shortest (median 6.5, 8.0 and 8.0 m).
4. **How many assets have verified width?** 0 of 238. WIDTH_STATUS = UNKNOWN.
5. **How many assets have verified height?** 0 of 238 for H_deck, H_clearance and H_structure.
6. **Are height definitions consistent?** No height values are available to compare. The audit keeps deck elevation, clearance, structural depth, absolute elevation and height above ground explicitly separate.
7. **How many effective SAR resolution elements represent each bridge?** N_L = UNAVAILABLE for all 238 because physical range/azimuth resolution metadata is absent. Only a sampling-element diagnostic (N_sample; median 2.9) is reported; it indicates marginal longitudinal sampling for most short bridges but cannot establish resolution sufficiency.
8. **Are small bridges systematically less observable?** Descriptively, availability rates vary across length strata, but the association is confounded with morphology and acquisition geometry. The audit reports association, not causation.
9. **Does bridge length explain substantial OCV variation?** Yes for A (R2=0.241) and D (R2=0.424); moderate for F (0.184) and S (0.175); limited for P (0.155) and gamma2 (0.048).
10. **Does height sensitivity create meaningful geometric ambiguity?** Potentially for tall structures: at 10 m offset many assets exceed their native support half-width in the ground-range direction. Without verified heights this remains a scenario, not a finding about actual bridges.
11. **Are morphology classes comparable within overlapping dimension ranges?** No common interquartile length support exists across all six classes; pairwise overlap exists but is incomplete. Morphology contrasts are not dimension-independent.
12. **Which dimension variables are independently identifiable?** Documented length is identifiable. Geometry length, morphology, incidence, orbit, support cells and N_sample are partially identifiable. Width, height and effective resolution are not identifiable.
13. **Which variables should enter R3?** Primary: log documented length, morphology class, incidence angle and orbit direction. Sensitivity: geometry length, N_sample, small-overpass indicator and support cells. Width/height require additional measurement.
14. **What additional data are required?** Verified deck width; deck elevation, clearance and structural height with a documented vertical datum; asset-scale ground elevation; and frozen range/azimuth resolution metadata.

## Validation

Validation status: `PASS`; 25 checks, 0 failed.

All artifacts are under `data/analysis/asset_dimension_audit_v1/`. No frozen artifact was modified and no OCV value was recomputed.

## Canonical result

- Canonical result SHA-256: `0dcca2a06e6baacedffa4befbe8bf0e82005322056df55ee647b371b916d1606`
