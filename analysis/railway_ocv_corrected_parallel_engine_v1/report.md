# RAILWAY_OCV_CORRECTED_PARALLEL_ENGINE_V1

Implementation and validation of the corrected, bounded, deterministic Go
processing engine for railway OCV reprocessing. The 238-bridge population was
not executed.

## 1. Code location

`/home/projects/research/morphology/analysis/railway_ocv_corrected_parallel_engine_v1/code` (module `railwayocv`, Go 1.24.4). Scientific entrypoints:
`paper2.ComputePersistence` (`PAPER2_P_V1`) and `paper2.Shift` (`PAPER2_S_V1`).

## 2. Source revisions

- research/morphology: `b4c296f2144891e5957c9f9fa29666d565ef60b4`
- observability-platform: `548d4ccdb83791f67e32ce2aa03547163d1d5a16` (support hardening present, uncommitted; diff SHA `3d7c62137b2423258fc134116efa9ae540ff21136056c16097bcf77a6bf4e43d`)
- erlking_mvp: `32e53901164b598a75791eaba9a2e60469473a18`
- Paper-2 formula reference canonical: `f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d`
- Implementation audit canonical: `d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290`

## 3. Implemented P correction

`P(d) = mean_{p in m_d} freq[p]` with `freq[p] = (1/n_used) sum m_d[p]` over the
eligible majority-shape dates. Eligible empty masks stay in `n_used` and
contribute zero; their own P is null. Unavailable observations are excluded, not
converted to zero. Duplicate eligible acquisition identities fail closed.
Operator identifier: `PAPER2_P_V1`; A/D/F/gamma2 are unchanged.

## 4. Implemented S correction

Fixed 3 x 9 deck band centred at the full-chip anchor; reference is the median of
the ROI minus band (54 cells) with a 1.0 fallback; the qualified mask is
`band AND intensity >= 1.5 * reference`; the peak is the brightest pixel inside
the band only (row-major first tie); S is the Euclidean centroid-to-band-peak
distance. The global-window peak is never used. Operator identifier: `PAPER2_S_V1`.

## 5. Support validation

Every acquisition uses a support validated against its own annotation: asset
geometry, acquisition/channel/source identity, annotation SHA and geometry SHA,
relative orbit, polarization, burst context, native window origin and
dimensions, support cells and registration identity. Matching `SupportID` or
support SHA alone is insufficient. Mismatch fails closed with
`SUPPORT_ACQUISITION_MISMATCH`. Legacy supports remain readable but cannot
bypass validation.

## 6. Worker architecture

Three bounded pools (`code/internal/engine`): SAR_IO, OCV_COMPUTE and
PERSISTENCE, connected by bounded channels. P is computed only in PERSISTENCE.

## 7. Concurrency configuration

Defaults 4 / 8 / 4, queue capacity 32. Invalid, zero or unbounded values are
rejected. Context cancellation, explicit shutdown and bounded channels are
tested.

## 8. Persistence dependency barrier

Persistence runs only after every required acquisition job is terminal. Failed
jobs make the series `NOT_ASSESSABLE` and remain in accounting; P is never
computed from an incomplete series. Acquisitions are sorted by timestamp and
acquisition ID.

## 9. Checkpoint / resume

Sealed checkpoints bind job/source/annotation/geometry identity, contract
version, output hash and completion status. Resume verifies all of them, rejects
stale or tampered checkpoints, and revalidates support. Failed jobs are not
resumed.

## 10. Golden reference parity

P fixtures: 15 / all match: True.
S fixtures: 12 / all match: True.
Tolerance 1e-12. Expected values come from the authoritative
manual fixtures; historical Go output was never used as expected truth. Two
separate golden processes produced identical output:
True.

## 11. Regression results

`go test ./...`: PASS;
`go vet ./...`: PASS;
historical Paper-2 reference tests: 46 passed;
audit tests: 14 passed.

## 12. Race detector

`go test -race ./...`: PASS.

## 13. Benchmarks

Synthetic workloads only (label
`SYNTHETIC_ENGINE_BENCHMARK_NOT_SCIENTIFIC_EVIDENCE`). Identical workload:
96 acquisitions / 12 series.

| config | IO/Compute/P | wall s | acq/s | peak heap B | retries | reuse |
|---|---|---|---|---|---|---|
| io4_compute4_persist2 | 4/4/2 |
| io4_compute8_persist4 | 4/8/4 |
| io8_compute8_persist4 | 8/8/4 |

Measured results are in `benchmark_results.json`; the largest worker count is not
assumed optimal.

## 14. Determinism

Two independent determinism processes were byte-identical:
True. Aggregate digests equal:
True. Job identities identical:
True; checkpoint hashes identical:
True; series results identical:
True. Volatile timing fields are excluded
from scientific hashes.

## 15. Freeze-boundary verification

Population canonical: `55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5` (match:
True); result files checked: 6,
failures: 0. Paper-2 and audit manifests and
golden fixtures were re-verified by hash. No frozen artifact, mask, support,
Paper-3 result or R1-R5.1 stage was modified. The historical Go runner was not
modified in place.

## 16. Remaining limitations

- No SAR was downloaded and the 10-15 bridge pilot was not executed.
- Benchmarks use synthetic 9x9 chips; they measure engine overhead and are not
  scientific evidence or a performance optimum.
- A, D, F and gamma2 are unchanged canonical dimensions and are not recomputed
  or redefined by this P/S engine; the pilot would carry them from the frozen
  OCV observation contract.
- Full SAR projection and annotation parsing sit behind the `Source` adapter.
  The engine validates acquisition-specific support context but does not
  re-derive SAR geometry from raw SLC bytes in this stage.
- Acquisition-specific support validation binds the supplied context to the
  current acquisition; real authorized SAR access is required for the pilot.
- The corrected railway observations do not yet exist.

## 17. Final status

`DONE_CORRECTED_ENGINE_VALIDATED`

## 18. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`); registration target
`/home/projects/erlking_mvp/paper3/scripts/_ocv_reproducibility.py`.

## Stage registration

Registered additively through the authoritative `_ocv_reproducibility.py`
mechanism; see `provenance/stage_registration.json`. Historical stage entries
were not modified.
