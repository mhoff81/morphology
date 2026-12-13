# RAILWAY_BRIDGE_GEOMETRY_REFERENCE_VALIDATION_V1

Independent, read-only geometry and elevation reference audit for the two
frozen railway bridges. No OCV or P was recomputed; no SAR was downloaded.

## 1. Bridges

- `study-bridge:0622ea225424b863bd11261a` — PLATE_GIRDER, 11 m, DB InfraGO
  line 4801.
- `study-bridge:61624f49c656f5c4fe99cec3` — BOX_GIRDER, 360 m, DB InfraGO
  line 4080.

## 2. Input integrity

`input_integrity = PASS`. End-to-end SLC validation
`5b70941387ec03a25ecc358820cb4170a93b256d7eb0a404cace3426ad7d58c9` / `39fffd6150fa19120a7dddf7c8dd0f30aab3ac3555b3bd729bc55e86a7e1894d`, longitudinal physical
support `f68bd384b6b1e6598119a0c6a3ead79118b7bbe302c001d026eb8af27c76107d` / `dc41544f8a2d43ae7113ba4329970129451f03884ebf2749f15a26463b89a8bf`, population
`55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5` and Paper-2 `f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d` were verified.

## 3. Independent sources

Recovered: OpenStreetMap bridge geometry (ODbL), SRTM 90 m terrain and EU-DEM
25 m terrain. DB InfraGO is the original asset source and is not independent
of the frozen centerline. No survey, verified footprint or official deck
elevation was available. Every source is snapshotted and hashed.

## 4. Identity matching

OSM bridge records match Bridge A by line `4801` plus location and Bridge B by
line `4080`, name `Glemstalbrücke`, length and location. Candidate match and
rejection reasons are recorded; proximity alone was not used. Neighboring
parallel railway bridges were rejected.

## 5. Deck footprints

Bridge A: `CENTERLINE_ONLY`; no deck width or footprint was fabricated.
Bridge B: `APPROXIMATE_FOOTPRINT` from an OSM `man_made=bridge` polygon
(length 348 m, area 4733.8 m², implied width 6.54 m). Neither is a verified
surveyed deck footprint.

## 6. Elevation and vertical reference

Bridge A has terrain-only elevations: SRTM 302.0 m and EU-DEM 303.945 m; deck
height is not established. Bridge B has SRTM 268.0 m and EU-DEM 247.324 m
(a 20.676 m terrain-model difference) and an OSM `height=54 m` mapping tag,
but no vertical datum. Absolute deck elevation is `NOT_ESTABLISHED` for both.
`VERTICAL_REFERENCE = NOT_COMPARABLE`; no elevations were combined across
datums and no geoid transformation was assumed.

## 7. Terrain and surface model

SRTM 90 m and EU-DEM 25 m are terrain models, not bridge-deck DSM/LiDAR. The
large Bridge B difference reflects valley/surface representation uncertainty.
No single-pixel deck-height inference was made.

## 8. Independent geolocation

Metric OSM-to-frozen-centerline and OSM-to-SAR-support distances were computed
without adjusting SAR supports. Mean distances are recorded per bridge. The
comparison supports relative location consistency, not absolute attribution.

## 9. Height and layover

Incidence 33.724° and
1.498 m range shift per metre height
were verified. Bridge B's 54 m mapping height implies about
80.9 m of
height-dependent range shift. Layover and shadow remain `NOT_ESTABLISHED`;
bridge B has multiple-scatterer ambiguity. Hypothetical heights are labelled
illustrative and were not presented as measured.

## 10. Absolute attribution

Bridge A: `ABSOLUTE_ATTRIBUTION_NOT_ESTABLISHED` — identity/location only;
no verified footprint or deck elevation.
Bridge B: `ABSOLUTE_ATTRIBUTION_LIMITED` — independent identity, approximate
footprint and documented height tag, but no survey geometry, vertical datum or
bounded absolute geolocation.

## 11. Longitudinal P implications

Technical P validity and relative support consistency remain as in the
longitudinal audit. Independent evidence strengthens identity and relative
location, but does not promote either series to absolute physical attribution.
`P_PHYSICAL_INTERPRETATION = SUPPORTED_WITH_LIMITATIONS` remains; physical
scatterer identity is `NOT_ESTABLISHED`.

## 12. Evidence adequacy

Bridge A: `EVIDENCE_INSUFFICIENT` for absolute attribution.
Bridge B: `EVIDENCE_PARTIALLY_SUFFICIENT`.
Minimum additional evidence: survey-verified deck footprint, deck elevation
with vertical datum, and independent geodetic control. No additional SAR is
recommended.

## 13. Hypotheses

H1 supported; H2 inconclusive; H3 not supported; H4 supported for relative
location only; H5 not supported; H6 not supported.

## 14. Scientific limitations

Absolute attribution is not established. The audit does not infer deck-level
scatterer identity, structural damage or safety. Independent mapping sources
are not surveys; OSM positional accuracy and the OSM height datum are not
documented.

## 15. Freeze boundary

Frozen inputs and historical research were not modified. Only this stage was
registered additively.

## 16. Final status

`DONE_PARTIAL_GEOMETRY_REFERENCE`

## 17. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
