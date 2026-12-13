# S_ASSET_REFERENCE_GEOMETRY_AUDIT_V1

Read-only scientific contract audit of the S reference geometry. No frozen
input, historical result, golden fixture, canonical contract or engine source
was modified. No railway OCV or S value was recomputed.

## 1. Paper-2 source verification

- Paper-2 formula reference canonical `f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d` and manifest `976582352ccc0e7807a1423f6d9be6eee61de19f07058c555a97ed9139bf6ee3`: verified by recomputation.
- Implementation audit canonical `d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290`: verified.
- Corrected engine canonical `c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814`, manifest `bc123a5029bf7a8afe6775501215850cde6f56173be27143b2563a9fa8b2524a`: artifact hashes and registration verified.
- Published Bautzen module SHA-256 `9c63b5e89e1f51255c66f8e950bdb506da05f8be90de8cce292028a34ab796a7`: matches the frozen provenance.
- Golden fixtures P `6b8017093d87d44223c40c8f306aad8405d31e211600c0011acc1936568fbe62`, S `09f6f2dd264d3cf145cc537b71ffc0273516e17f38f64089516b4135c74ef5f8`: unchanged.
- Frozen population canonical `55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5`: verified; 6 result files intact.

## 2. General S definition

Paper 2 Table 1 defines S as the "Displacement of the echo mask relative to a
reference position" (Spatial displacement); Appendix A labels the axis
"centroid-to-peak shift S [px]". The general operator is therefore the Euclidean
distance between the qualified echo-mask centroid and a reference peak inside a
reference search domain.

The paper does not define a universal reference-region construction. The
required parameters are the qualification rule, the reference search domain, the
peak selection rule, the coordinate system and the missingness policy.
`GENERAL_REFERENCE_RULE_NOT_ESTABLISHED`.

## 3. Bautzen-specific configuration

The published Bautzen module uses a fixed 3x9 deck band at the chip/deck center
with `ANCHOR_HALF=4`, `COL_HALF=4`, `BAND_HALF=1`, `K_LOCAL=1.5`,
`CONTRAST_DETECT=1.5`. The band is metric-derived: 9 columns from the 28.90 m
deck axis at 3.37 m/px and 3 rows from fused deck edges at 12.38 m/px. The module
and README state that only the mask layer is swapped and that the deck-local
band peak is used because the global maximum is clutter. Other published sites
use the project-wide global echo rule and global peak. The 3x9 band is
Bautzen-specific, not universal.

## 4. Historical railway S implementation

The frozen population declares profile `PEAK_MEDIAN_NUMPY_V1/1`, which returns
`GLOBAL_WINDOW_PEAK`. The historical path scans the asset-projected measurement
support (`ASSET_PROJECTED_OCV_SUPPORT_V2`), takes the global maximum within that
support, and computes `S = hypot(centroid - peak)`. S is present for
6832 observations across
220 assets. This is a different peak
convention from the Bautzen band.

## 5. Corrected Go engine S implementation

`code/internal/paper2/s.go` hard-codes the Bautzen constants and the
`rows//2, cols//2` anchor. `Shift(intensity, valid)` accepts no reference
geometry and no measurement-support cells. The engine validates support identity
but does not use it to restrict S. It is a faithful Bautzen band-peak
implementation, not an asset-parameterized general S operator. Its 12 S golden
fixtures pass (True), which establishes the
tested configuration only.

## 6. Parameter provenance

The parameter table in `s_parameter_provenance.json` classifies the metric,
centroid and normalization as universal; the reference domain, anchor, band
sizes, thresholds and background as asset-specific or implementation defaults.
Hard-coding the 3x9 values does not make them universal; applied to railway they
are unjustified defaults.

## 7. Railway reference geometry coverage

The population stores canonical geometry identity and per-observation projected
measurement supports (25 to 4347 cells,
median 35.0), but no explicit S
reference region and no reference/band/anchor columns. The measurement support
is `DERIVABLE_FROM_FROZEN_CONTRACT`; a railway-specific S reference region is
`REFERENCE_NOT_ESTABLISHED`. The frozen support contract's `3x9` wording
describes the Paper-2 band and is inconsistent with the variable supports
actually used.

## 8. Golden fixture limitations

All 12 fixtures use centered 3x9 bands on 9x9, 11x11 and 9x21 chips, plus
missing/invalid cases. They validate centroid/distance arithmetic, band-only
peak selection and boundary behaviour. They do not test alternative
reference-region size or position, asset-projected support, asset-specific
anchors or different acquisition projections, so they do not establish
cross-asset applicability.

## 9. Cross-asset applicability

A fixed axis-aligned 3x9 pixel band spans different physical regions as pixel
spacing changes and cannot follow bridge axes that vary from
0.27 to
89.87 degrees
relative to the range look (median
47.36).
Bautzen is `SUPPORTED_BY_CONTRACT`; railway transfer is `NOT_ESTABLISHED`; the
claim of comparable physical regions is `CONTRADICTED_BY_GEOMETRY`.

## 10. Scientific validity

- A. General S operator: `PARTIALLY_VALIDATED`.
- B. Reference geometry justified: `PARTIALLY_VALIDATED`.
- C. Configuration applicable to railway: `NOT_ESTABLISHED`.

These are deliberately separate; Bautzen golden success does not validate the
railway configuration.

## 11. Required corrections

Primary requirement: `ASSET_REFERENCE_CONTRACT`. Secondary:
PARAMETERIZATION_ONLY, SCIENTIFIC_DEFINITION_CLARIFICATION, NEW_VERSIONED_S_IMPLEMENTATION. The general formula needs no change; the
asset configuration, measurement-support use and reference-peak domain do. No
universal reference geometry is recommended and no change was implemented.

## 12. Pilot readiness

`NOT_READY`. The corrected 12-bridge pilot must
not silently use the Bautzen 3x9 configuration. Conditions to become ready are
listed in `pilot_readiness.json`.

## 13. Freeze-boundary verification

Inputs were read only. No Paper-2 source, published code, golden fixture,
population result, historical Paper-3 stage, R1-R5.1 artifact, canonical
contract, support hash or engine source was modified. Relevant existing tests
ran in isolated temporary copies; `git diff --check` passed in all three
repositories. The audit was replayed twice with identical findings, figures,
canonical hash and manifest hash. Only the new audit stage was registered
additively through the authoritative mechanism.

## 14. Final status

`DONE_S_ASSET_CONFIGURATION_GAP_CONFIRMED`

## 15. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`); registration target
`/home/projects/erlking_mvp/paper3/scripts/_ocv_reproducibility.py`.
