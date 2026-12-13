# RAILWAY_S_REFERENCE_PARAMETERIZATION_V1

Controlled implementation and validation of the explicit, versioned
asset-specific S reference-geometry contract. The frozen corrected engine, the
S audit, Paper-2, the railway population and all historical stages were read
only. Railway S is not claimed ready.

## 1. Code location

`/home/projects/research/morphology/analysis/railway_s_reference_parameterization_v1/code` — module `railwaysref`, a new versioned copy of the corrected
parallel engine. Generic operator: `internal/paper2/s_contract.go` and
`s_compute.go`; profiles: `bautzen.go`, `railway.go`, `legacy.go`; engine
integration: `internal/engine/compute.go`.

## 2. Source revisions

- research/morphology `b4c296f2144891e5957c9f9fa29666d565ef60b4`
- observability-platform `548d4ccdb83791f67e32ce2aa03547163d1d5a16`
- erlking_mvp `32e53901164b598a75791eaba9a2e60469473a18`
- Paper-2 reference `f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d`; corrected engine `c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814`;
  S audit `bd4ede280b68d99a611bd635edf9958f0aa16052836000d482f9eccf8210bf88`; population `55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5`.

## 3. S reference contract

`S_REFERENCE_GEOMETRY_V1` requires explicit reference-geometry identity, asset
and acquisition identity, annotation SHA, measurement support identity,
coordinate system, region and region type, source and contract version, and a
reference hash. Categories are `ASSET_SPECIFIC_REFERENCE`,
`ACQUISITION_PROJECTED_REFERENCE`, `BAUTZEN_REFERENCE` and `LEGACY_REFERENCE`,
and are not interchangeable. Missing reference fails closed as
`NOT_ASSESSABLE / REFERENCE_GEOMETRY_NOT_ESTABLISHED`.

## 4. General operator implementation

`ComputeS` validates the reference, selects the peak inside the region, computes
the centroid of the supplied authoritative qualified mask and the Euclidean
distance. The generic files contain no Bautzen band, anchor, threshold,
background or 3x9 constant (G1 scan: `True`).

## 5. Bautzen profile

`BAUTZEN_OPENBRIDGELAB_S_V1` is explicitly selected. It preserves the published
3x9 band, chip/deck anchor, thresholds and band-peak semantics. Bautzen S golden
parity is `True` (12/12). It is not an implicit
default.

## 6. Railway profile

`RAILWAY_S_REFERENCE_V1` starts at `REFERENCE_NOT_ESTABLISHED`. No railway
reference geometry is populated. Missing reference returns S null,
`NOT_ASSESSABLE`, reason `REFERENCE_GEOMETRY_NOT_ESTABLISHED`. Bautzen and legacy
references are refused; there is no global-peak or Bautzen fallback. A/D/F/
gamma2/P remain independent (S15).

## 7. Legacy profile

`PEAK_MEDIAN_NUMPY_V1/1` retains `GLOBAL_WINDOW_PEAK` only through an explicit
compatibility path. Historical S values are not rewritten or relabelled, and the
legacy profile is never selected silently by corrected S.

## 8. Reference validation

Reference validation checks identity, annotation, measurement support,
coordinates, provenance, reference hash, region non-empty and region containment
in the eligible support. It never validates by array shape alone. Typed reasons
are preserved for every failure; NOT_ASSESSABLE is never encoded as zero.

## 9. Golden parity

P: 15/15 unchanged. Bautzen S: 12/12 unchanged. Independent profile tests:
S01 explicit Bautzen; S02 missing railway; S03 different region size; S04
different position; S05/S05b outside support and hash mismatch; S06 annotation;
S07 support; S08 asset; S09 empty region; S10 empty mask; S11 deterministic tie;
S12 checkpoint mismatch; S13 no global fallback; S14/S14b no Bautzen fallback;
S15 S unavailable while other dimensions remain valid. All missingness cases
pass: `True`.

## 10. P regression

P golden 15/15 and engine P tests pass. The P operator files are byte-identical
to the frozen engine: `{'p.go': True, 'p_compute.go': True}`.
A/D/F/gamma2 are carried through unchanged and remain valid when S is
NOT_ASSESSABLE.

## 11. Worker regression

SAR_IO, OCV_COMPUTE and PERSISTENCE pools, bounded queues, cancellation, shutdown
and barrier semantics are preserved. Worker functions and driver files are
identical to the frozen engine: `True`.
Race detector: `True`. Determinism tests pass.

## 12. Checkpoint validation

Checkpoints now bind the S profile, S contract version, S reference geometry ID
and hash in addition to asset/acquisition/annotation/support identity and output
hash. A Bautzen checkpoint is rejected for railway S; a legacy checkpoint is not
used for corrected S; stale and tampered checkpoints are rejected. All
checkpoint tests pass: `True`.

## 13. Scientific acceptance

G1–G10: `True`. Railway S scientific readiness remains
`False`; the accepted stage validates software parameterization and fail-closed
behaviour, not a railway reference geometry.

## 14. Remaining limitations

- No railway reference geometry is invented or approved; railway S remains
  NOT_ASSESSABLE.
- No railway reprocessing was executed and no SAR was downloaded.
- A/D/F/gamma2 are carried, not recomputed; their scientific definitions are
  unchanged.
- Future approved railway references must supply the full contract and pass the
  same validation before S can be computed.

## 15. Freeze-boundary verification

All input manifests and artifact hashes were verified. The corrected engine,
S audit, Paper-2 reference, published code, golden fixtures, population and
historical stages were not modified. `git diff --check` passes in all three
repositories. Relevant tests ran in isolated temporary copies. Only the new
stage was registered additively.

## 16. Final status

`DONE_S_PARAMETERIZATION_VALIDATED`

## 17. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`); registration target
`/home/projects/erlking_mvp/paper3/scripts/_ocv_reproducibility.py`.
