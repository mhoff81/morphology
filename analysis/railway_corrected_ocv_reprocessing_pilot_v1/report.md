# RAILWAY_CORRECTED_OCV_REPROCESSING_PILOT_V1

Controlled corrected OCV reprocessing pilot on real Sentinel-1 SLC evidence.
The frozen population, Paper-2, the corrected engine and the real-SLC
validation batch were read only. Railway S is NOT_ASSESSABLE throughout.

## 1. Scope

Bounded pilot over 12 railway bridges selected before processing
from the 88 bridge intersection of the frozen
238-asset population and the real-SLC validation batch. No full-population
reprocessing was executed.

## 2. Selected bridges

`study-bridge:0622ea225424b863bd11261a`, `study-bridge:0a88fc48e6bb3c1235ca5286`, `study-bridge:124291f255ca8559236f5ace`, `study-bridge:1ad1a9a4f1164b77e994f588`, `study-bridge:32914c2ec5ab56ddd9e6d12d`, `study-bridge:4bf1a81ab05c108896cddb20`, `study-bridge:61624f49c656f5c4fe99cec3`, `study-bridge:6d0b654d08bfb8e64c297e66`, `study-bridge:7a1138ab28d14006b9c6a400`, `study-bridge:92856287a718dd10756065a0`, `study-bridge:d653bc5013dc4ad615a66da5`, `study-bridge:f87b04c68ac69bd6d3d1c55c`

Selection is recorded in `pilot_selection_contract.json`; slots cover structure
class, span, ASC/DESC geometry, historical support reuse, historical P
availability and multi-observation corrected series. Corrected OCV values were
not used.

## 3. Input integrity

`input_integrity = PASS`. Population
`55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5`, Paper-2 `f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d`, morphology audit
`d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290`, corrected engine `c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814`, S
audit `bd4ede280b68d99a611bd635edf9958f0aa16052836000d482f9eccf8210bf88`, S parameterization `5fce1136eaa807a82a2b442295e0b3041e289bb6eea400eb82948ab3640fa8b7` and
real-SLC batch `40cef0682f0684db4f8ef185ef39836638fb6d75afbefa7e333215cce4bbbffa` all verified with artifact hashes.

## 4. Real SAR source adapter

Live CDSE S3 adapter status `VALIDATED` for product
`4e7dffed-c7c6-49f1-86ec-75822983b1d6`: manifest, annotation and a bounded
4194304 byte complex measurement prefix were
retrieved and hashed. Raw bytes are stored only under the private root. No
credential is written to this stage.

## 5. Acquisition coverage

16 eligible real-SLC observations from 8
products; 7 products reused from the frozen real-SLC
validation batch. Ineligible acquisitions are recorded with typed reasons.

## 6. Acquisition-specific supports

16 of 36 selected support
rows validated against their own acquisition annotation, geometry, window and
source product; 14 failed closed and
6 were not established. Across the whole frozen
real-SLC batch, 68
accepted support rows were annotation-mismatched with their own product and
were rejected; only 97
own-annotation accepted supports were admissible. Failed and not-established
acquisitions are excluded and never replaced by a reused support. Support
validation is not based on array shape or matching SHA alone.

## 7. Physical attribution

Computational validity is separated from physical attribution. Physical
attribution is `NOT_ESTABLISHED` for every observation because the bounded
pilot has no independent elevation, layover, shadow or scatterer evidence. No
unknown value is reported as PASS.

## 8. Corrected echo masks and OCV

Masks are the real-SLC validation batch's acquisition-specific qualified echo
masks, materialized from real Sentinel-1 products and not reused from the
frozen historical population. A/D/F/gamma2 are the platform values attached to
those observations. S is null with `NOT_ASSESSABLE` and
`REFERENCE_GEOMETRY_NOT_ESTABLISHED` for all observations.

## 9. P

P is computed only for compatible series with at least two eligible
observations sharing asset, channel, registration and native support rectangle.
Eligible empty masks stay in the denominator; unavailable observations are not
zeros. 0
bridges have a corrected P series.

## 10. Historical comparison

16 matched observations. Transitions:
`{'QUALIFIED_TO_UNQUALIFIED': 0, 'UNQUALIFIED_TO_QUALIFIED': 0, 'UNCHANGED': 16, 'HISTORICAL_MISSING': 0}`. S is not compared numerically because corrected
railway S is NOT_ASSESSABLE.

## 11. P-series comparison

`p_series_comparison.json` reports historical and corrected series lengths,
availability and effects. Differences are not all attributed to the P
denominator.

## 12. Performance

Measured engine analysis: 0.029 s for
16 eligible jobs
(548.8 obs/s). Live source
retrieval throughput:
14.56 MB/s. Mask
materialization timing belongs to the frozen real-SLC batch and is not
re-invented here.

## 13. Full-population estimate

84227 inventory acquisitions and
14949.5 GB of estimated source
volume. Estimates are ranges with stated uncertainty; linear scaling is not
assumed. Full reprocessing was not executed.

## 14. Scientific acceptance

G1–G12: `True`. Railway S scientific readiness remains
`False`; S must remain NOT_ASSESSABLE until an authoritative railway reference
geometry is supplied.

## 15. Limitations

- The pilot reuses the frozen real-SLC validation batch's materialized masks
  and platform OCV values; it does not re-download full SLC products for all
  selected acquisitions.
- Physical attribution is NOT_ESTABLISHED.
- P coverage is bounded by the available compatible temporal sets.
- No intervention detection, predictive model or structural-damage inference
  was performed.

## 16. Freeze boundary

Input manifests and artifact hashes verified. Frozen population, Paper-2,
morphology audit, corrected engine, S audit, S parameterization, real-SLC batch
and historical Paper 3 were not modified. Only this stage was registered
additively.

## 17. Final status

`DONE_CORRECTED_PILOT_VALIDATED`

## 18. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
