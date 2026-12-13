# OCV_PHYSICAL_ATTRIBUTION_CLAIM_BOUNDARY_V1

Read-only scientific claim-validity audit. No OCV or P was recomputed and no
frozen scientific input was modified.

## 1. Published authority

Paper 1 defines infrastructure observability through persistent observation and
state discrimination. Paper 2 defines the six-dimensional OCV and states that it
characterizes the radar representation rather than structural condition; physical
interpretation requires independent measurements or validated models. The
published Paper-2 code archive is the authoritative P/S operator source.

## 2. Claim levels

Six separate levels are defined: radar measurement, geometric asset association,
longitudinal support comparability, absolute physical attribution, physical
scatterer identity and structural-state inference. They are not interchangeable
and are not a single score. Current: L1 satisfied; L2 and L3 satisfied with
limitations; L4 partial; L5 and L6 not established.

## 3. OCV dimension-specific requirements

A, D, F and gamma2 are per-acquisition echo-mask/response descriptors. S
requires an explicit asset-specific reference geometry; railway S is
`NOT_ASSESSABLE`. P requires a longitudinal eligible series and canonical
Paper-2 denominator semantics. The dimensions do not share identical evidence
requirements.

## 4. Computational validity

`COMPUTATION_VALIDATED` for the corrected eight-observation pilot: source
identity, independent SLC decoding, mask/OCV recomputation, Paper-2 golden
parity and deterministic replay. Computational success is not physical
attribution.

## 5. Geometric association

Both pilot bridges are geometrically associated with the intended assets through
independent mapping identity matches. Bridge A is centerline-only; Bridge B has
an approximate OSM footprint. Centerline proximity is not treated as deck-level
attribution.

## 6. Longitudinal comparability

Two three-acquisition groups are technically compatible (same registration and
native grid; support overlap 1.0 at one pixel diagonal; relative displacements
3.16–5.79 m). Relative spatial comparability is supported with limitations;
physical support identity is `NOT_ESTABLISHED`.

## 7. Absolute attribution

Bridge A: `ABSOLUTE_ATTRIBUTION_NOT_ESTABLISHED`. Bridge B:
`ABSOLUTE_ATTRIBUTION_LIMITED`. Vertical reference is `NOT_COMPARABLE`; survey
footprint, deck elevation and independent geodetic control remain missing.

## 8. Physical scatterer identity

Radar-cell recurrence and echo-population persistence are supported. Physical
scatterer persistence and structural-component attribution are
`NOT_ESTABLISHED`. Individual scatterer identity is not a universal prerequisite
for OCV computation.

## 9. P interpretation

A. Mathematically valid cell recurrence: supported.
B. Technically compatible longitudinal series: supported.
C. Relatively consistent physical support: supported with limitations.
D. Absolutely attributed bridge support: A not established; B limited.
E. Identical physical scatterers: not established.
P is not structural displacement.

## 10. S interpretation

The general S operator is preserved. Bautzen uses an asset-specific 3x9 band.
No railway reference geometry is established. Railway S remains null with
`NOT_ASSESSABLE`; Bautzen parameters and historical global-peak S are not
transferred.

## 11. Structural-state inference

OCV change is a change in radar observability, not automatic evidence of a
structural state transition, damage or safety. Independent SHM, inspection or
intervention evidence is required. No structural claim is made.

## 12. Cross-modality boundary

OCV is amplitude/echo-population based. PS-InSAR and EGMS are phase-derived
relative LOS measurements. SHM and inspection are independent evidence streams.
Interpretations are not merged and no sensor fusion is implemented.

## 13. Evidence matrix

`claim_evidence_matrix.csv` records claims C01–C16 with required and available
evidence, missing evidence, sources, applicable assets, limitations and status.
No numerical confidence scores are used.

## 14. Historical population

Historical support reuse and annotation mismatches are confirmed descriptively;
68 accepted support rows in the frozen real-SLC batch were annotation-mismatched.
Canonical Paper-2 P changes 3211 of 3558 historical P values. Historical S used
a global-window peak rather than the Bautzen band. Historical numerical
reproducibility is not physical validity; physical claims require corrected
reprocessing.

## 15. Corrected pilot

The corrected pilot supports independent computation, geometric association,
technical P compatibility and relative support consistency. Absolute attribution
is incomplete, physical scatterer identity is not established, and structural
inference is not supported. The two-bridge result does not generalize to the
238-bridge population.

## 16. Paper-3 readiness

Acquisition-geometry effects are ready with qualification. P persistence is
ready with qualification. Morphology, dimension, temporal and cross-asset
claims require the corrected population. S spatial-shift interpretation is not
established.

## 17. Corrected population policy

Descriptive radar measurement requires `COMPUTATION_VALID`; geometric asset
claims require `GEOMETRICALLY_ASSOCIATED`; relative longitudinal claims require
`LONGITUDINALLY_COMPARABLE`; absolute attribution claims require
`ABSOLUTELY_ATTRIBUTED`; structural-state claims additionally require
independent evidence. Scatterer identity is not a universal prerequisite.
Unsupported physical claims from geometric association alone are prohibited.

## 18. Wording guidance

Calibrated templates are provided for radar-observable representation, temporal
radar evidence, relative longitudinal consistency, physical asset attribution
and structural-state discrimination, with required qualifications and
prohibited overstatements.

## 19. Hypotheses

H1–H6 are supported as claim-boundary statements. This does not convert the
pilot into absolute physical validation.

## 20. Scientific limitations

The audit establishes an interpretation policy, not full-population physical
validity. Absolute attribution and scatterer identity remain incomplete.
Structural-state discrimination requires independent evidence.

## 21. Freeze boundary

Frozen inputs and historical research were not modified. Only this stage was
registered additively.

## 22. Final status

`DONE_CLAIM_BOUNDARY_VALIDATED`

## 23. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
