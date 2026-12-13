# RAILWAY_LONGITUDINAL_PHYSICAL_SUPPORT_VALIDATION_V1

Read-only scientific geometry and longitudinal physical-support validation.
No OCV or P was recomputed; no SAR was downloaded and no frozen input was
modified.

## 1. Population and acquisitions

Two frozen bridges: `study-bridge:0622ea225424b863bd11261a`, `study-bridge:61624f49c656f5c4fe99cec3`.
Eight independently reprocessed observations: four per bridge, two
three-acquisition P-compatible groups and two singleton controls.

## 2. Input integrity

`input_integrity = PASS`. End-to-end SLC validation
canonical `5b70941387ec03a25ecc358820cb4170a93b256d7eb0a404cace3426ad7d58c9` and manifest `39fffd6150fa19120a7dddf7c8dd0f30aab3ac3555b3bd729bc55e86a7e1894d`;
population `55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5`, Paper-2 `f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d`,
corrected engine `c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814` and S parameterization
`5fce1136eaa807a82a2b442295e0b3041e289bb6eea400eb82948ab3640fa8b7` were verified.

## 3. Asset geometry

Frozen geometry is `MULTILINESTRING` centerline in EPSG:4326, with no verified
bridge footprint and no documented coordinate uncertainty. The centerline is
not treated as the full bridge deck.

## 4. Intended target and projection

The primary groups share one intended asset geometry and one support
construction rule, so intended target identity is
`INTENDED_TARGET_IDENTICAL`. Acquisition-specific annotations, bursts,
windows and supports were verified. Support centroids lie
0.9–
6.6 m from the
frozen bridge centerline centroid in the independent geolocation check.

## 5. Physical support reconstruction

All eight supports were reconstructed as physical cell-center point sets using
each acquisition's own geolocation grid. Height was not assumed; inverse
mapping retains cell-center ambiguity.

## 6. Pairwise physical support overlap

6 primary pairs were evaluated (three per bridge).
Primary overlap and relative displacement are recorded in
`pairwise_support_overlap.json`. Area metrics are explicitly estimated from
documented pixel area, not from fabricated polygons.

## 7. Native pixel correspondence

For the P-compatible groups the native registration and grid are shared, so
correspondence is `GEOMETRICALLY_COMPARABLE`, not `EXACT_NATIVE_CORRESPONDENCE`.
The singleton controls use a different registration and are not comparable.

## 8. Relative geolocation

Relative support displacements were decomposed into range and azimuth using
local geolocation vectors. They are relative consistency checks, not
deformation measurements and not absolute asset attribution.

## 9. Height and layover

Bridge deck height is unavailable: `HEIGHT_STATUS = NOT_ESTABLISHED`.
Layover and shadow are `NOT_ESTABLISHED`. The documented sensitivity is about
1.50 m of range shift per
metre of unmodeled deck height; illustrative values are not an assigned bridge
height.

## 10. Uncertainty

Relative support uncertainty is bounded by pixel sampling and rasterization at
the documented pixel scale. Absolute attribution uncertainty remains
unquantified because bridge footprint, deck height and absolute geodetic
reference are missing. No missing metadata was assigned zero uncertainty.

## 11. Sensitivity

Pixel-center and relative registration sensitivity is
`STABLE`. Overall
`SENSITIVITY_STATUS = NOT_ASSESSABLE` because height
uncertainty cannot be bounded.

## 12. Longitudinal group validation

Validated groups: 0; limited:
2; not established:
2; invalid: 0.
The two primary groups are `LONGITUDINAL_SUPPORT_LIMITED`: relative physical
support correspondence is established, but height/layover and absolute
attribution remain open.

## 13. Physical interpretation of P

Technical P validity remains separate from physical support comparability,
physical asset attribution and physical scatterer identity. P physical
interpretation: supported with limitations for relative support; absolute
asset attribution and scatterer identity remain `NOT_ESTABLISHED`.

## 14. Independent validation

`INDEPENDENT_VALIDATION = PARTIAL`. Relative
geometry consistency was independently checked using frozen geolocation grids
and frozen bridge geometry. Absolute attribution is not independently
established.

## 15. Evidence adequacy

Missing evidence is dominated by bridge deck height, a verified bridge
footprint and an absolute geodetic reference. No additional SAR download is
recommended unless it addresses those gaps.

## 16. Hypotheses

See `hypothesis_assessment.json`. H1–H4 are supported for relative geometry;
H5 and H6 remain inconclusive because height/layover and absolute attribution
are not established.

## 17. Limitations

- Physical attribution is not established.
- The frozen geometry is a centerline, not a verified deck footprint.
- Bridge deck height and layover are unavailable.
- The analysis does not identify physical scatterers.
- No structural damage or change detection is inferred.

## 18. Freeze boundary

Frozen inputs and historical research were not modified. Only this stage was
registered additively.

## 19. Final status

`DONE_PARTIAL_PHYSICAL_SUPPORT_VALIDATION`

## 20. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
