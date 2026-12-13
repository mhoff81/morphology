# RAILWAY_OCV_END_TO_END_SLC_VALIDATION_V1

Controlled end-to-end real-Sentinel-1 complex-SLC validation for exactly two
railway bridges. Historical masks, historical OCV values, historical projected
supports and historical persistence values were not computational inputs.

## 1. Scope

Two bridges selected before independent OCV recomputation:
`study-bridge:0622ea225424b863bd11261a`, `study-bridge:61624f49c656f5c4fe99cec3`.
Four original IW1/VV complex SLC acquisitions were materialized and
independently decoded per bridge.

## 2. Input integrity

`input_integrity = PASS`. Population
`55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5`, Paper-2 `f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d`, corrected engine
`c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814`, S parameterization `5fce1136eaa807a82a2b442295e0b3041e289bb6eea400eb82948ab3640fa8b7`, corrected
pilot `fb3ffe2015cb1af71e6e7189a755e2c4698c8b04245abc3b6940d6140419ad61` and morphology audit
`d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290` verified with artifact hashes.

## 3. Original SLC source and complex decoding

4 original Sentinel-1 products were read through the
required IW1/VV channel payload. The independent decoder parsed each source TIFF
and decoded real CInt16 I/Q support samples for every selected acquisition.
Complex validation PASS: `True`. Invalid samples:
`0`;
detected zero samples (not filled): `1`.

## 4. Acquisition coverage

8 observations: 69
historical observations for Bridge A and 69
for Bridge B. Actual per-bridge count is 4, below the 5-10 planning target;
the actual count is preserved.

## 5. SAR geometry and acquisition-specific supports

Geometry validation PASS: `True`. Measurement supports PASS:
`True`; all supports are acquisition-specific and
annotation-matched (`True`). No historical
support was reused.

## 6. Physical attribution

Computational validity is separated from physical attribution. Physical
attribution is `NOT_ESTABLISHED` for every observation. The observations are
diagnostic evidence only and are not promoted to physically validated OCV.

## 7. Independently recomputed masks and OCV

Independent sample decoding, mask qualification and A/D/F/gamma2 recomputation
match the production real-SLC materialization for every selected observation:
`True`. Independent validation status:
`PASS`.

## 8. S handling

Every observation: `S = null`, `S_STATUS = NOT_ASSESSABLE`,
`S_REASON = REFERENCE_GEOMETRY_NOT_ESTABLISHED`. No Bautzen, global-peak or
chip-center reference was used.

## 9. Longitudinal compatibility and P

Longitudinal groups: `4`; technically compatible:
`2`; both validated:
`0`. Physical comparability remains
`NOT_ESTABLISHED`. P is calculated only for the technically compatible
registration groups; incompatible singleton groups are NOT_ASSESSABLE.

## 10. Historical comparison

Historical comparison was performed only after corrected outputs were frozen.
Matched observations: `8`. Transitions:
`{'QUALIFIED_TO_UNQUALIFIED': 0, 'UNQUALIFIED_TO_QUALIFIED': 1, 'UNCHANGED': 7, 'HISTORICAL_MISSING': 0}`. S is not compared numerically.

## 11. Scientific acceptance

G1–G13: `True`. Physical attribution validated:
`False`. Full-population
reprocessing is not authorized.

## 12. Limitations

- Physical attribution is NOT_ESTABLISHED; ground-level geolocation is not
  treated as proof of deck-level scatterer attribution.
- Only four acquisitions per bridge were available, below the planning target.
- P is technically compatible but not physically comparable.
- No predictive model, change detection or structural-damage inference was
  performed.

## 13. Freeze boundary

Frozen inputs and historical research were not modified. Only this stage was
registered additively.

## 14. Final status

`DONE_END_TO_END_SLC_VALIDATED`

## 15. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
