# RAILWAY_OCV_TEMPORARY_SLC_LIFECYCLE_FIX_V1

Corrects the resource-capacity preflight and temporary Sentinel-1 SLC
artifact lifecycle. The cumulative source archive is no longer treated as
simultaneous local storage. Temporary source bytes are released only after
durable scientific outputs are committed and verified, mirroring the
historical railway materializer.

## 1. Historical lifecycle implementation

- Repository revision: `32e53901164b598a75791eaba9a2e60469473a18`
- Cleanup timing: `AFTER_DURABLE_ARTIFACT_COMMIT`
- `paper3/tools/go/cmd/paper3streamingsource/engine_evict.go` sha256 `67edc47afbfc7a2838f800d3042ebfdc1650cd42e919eb5d63d03504b45b5f99`
- `paper3/tools/go/cmd/paper3streamingsource/staging.go` sha256 `cd8903b91f632675edc2a731bd57632168870debdceb69590abbd22829e86a61`
- `paper3/tools/go/cmd/paper3streamingsource/state.go` sha256 `b2be8ce5f94c5e46029810c4c09f3ab447dc7b27daef4ebd93f05da430df254b`
- `paper3/tools/go/cmd/paper3streamingsource/capacity.go` sha256 `d0227553db24c310d95a0dbfafeb5093a74a76171ba3339dc83ada394cf7ed5c`
- `paper3/tools/go/cmd/paper3realslc/materialize.go` sha256 `d3582c593dc473ba72ee0947b9c17e7d71ed700726275914f5f03e6a10318b6f`
- `paper3/scripts/_corrected_ocv_population.py` sha256 `788f44e9b99b3378e42dcf06810957ba2ee7143a056697fbd22de292be21906e`

Primary eviction is `Engine.evictProduct` in `engine_evict.go`: staged
payload only, after `ManifestCommitted` and `FanoutVerified`, with lease
fencing and idempotent release. `materializer.evictSource` evicts after
the durable results JSON is committed. Python orchestration aggregates to
`work/completed/<id>.json` and removes per-product roots in `finally`.

## 2. Files created

`code/lifecycle.py`, `code/build_v1.py`, `tests/test_lifecycle.py`,
`results/`, `figures/`, `provenance/`, and the required stage artifacts.

## 3. Tests executed

- engine: pass=True
- s_param: pass=True
- historical_lifecycle: pass=True
- lifecycle tests (T01-T18): True
- Paper-2 golden: True
- Morphology tests: True
- git diff --check: research_morphology=PASS, observability_platform=PASS, erlking_mvp=PASS

## 4. Input integrity

`input_integrity = PASS`. Engine, S-parameterized
engine, blocked V2 stage, end-to-end SLC validation, claim boundary, frozen
population, real-SLC batch and golden fixtures verified read-only.

## 5. Artifact lifecycle classification

12 artifact types classified:
temporary workspace, reusable immutable cache and durable scientific
artifacts are separated. Only TEMPORARY artifacts under the authorized
root are cleanup-eligible.

## 6. Peak-storage resource model

- Maximum individual SLC: 4306916456 bytes
- Peak at concurrency 1: 5447767144 bytes
- Cumulative source volume: 3339381809816 bytes (not a
  simultaneous requirement).

## 7. Updated resource preflight

- Lifecycle-aware: True
- Capacity status: `SUFFICIENT_WITH_THROTTLING`
- Max concurrent source jobs: 1
- Free exceeds peak at concurrency 1: True

## 8. Existing Go worker integration

The frozen corrected Go engine and S-parameterized engine were reused
unchanged. No second worker framework was implemented.

## 9. Source-product ownership

Per-product ownership records track active, pending and completed
consumers with in-process locks, `fcntl.flock` and monotonic fencing.
Shared products are never deleted while any consumer is active/pending.

## 10. Temporary SLC cleanup

- Staged bytes: 235788
- Released bytes: 236508
- Deleted outside authorized root: 0

## 11. Failure/cancellation handling

9 failure categories have explicit retention
and cleanup behaviour; deferred cleanup uses `CLEANUP_DEFERRED`.

## 12. Crash recovery

Startup scans only the authorized temp root; it uses verified ownership
and durable dependencies, never modification time alone. Verified orphans
may be removed; unverified orphans and interrupted products are retained.

## 13. Checkpoint/resume

Sealed per-product checkpoints bind product, source and temporary
identity. Cleanup occurs after sealing and durable verification; resume
reuses verified durable outputs and reacquires source bytes only if needed.

## 14. Real-SLC validation

- Jobs: 41
- Successful: 40
- Products: 4
- Cache hits: 8
- Cache-miss derived: 32
- Empty-mask jobs: 4
- Failed acquisition: 00322109-274e-451d-b326-de97f844000c
- No full SAFE downloads; no full 238-bridge reprocessing.

## 15. Peak disk and memory measurements

- Measured peak staged bytes: 60053
- Peak temp root bytes: 60053
- Peak process RSS and precise timings: see `resource_measurements.json`.
- Deleted bytes: 236508

## 16. Scientific regression

- Compared observations: 8
- Scientific outputs identical: True
- Golden fixtures modified: False

## 17. Deterministic replay

- Two engine replays identical: True
- Matches frozen E2E run: True

## 18. Capacity decision

`SUFFICIENT_WITH_THROTTLING` at concurrency 1. Full-population capacity is
not declared from this bounded validation; the maximum-product envelope
still requires a dedicated bounded test in V2.

## 19. V2 continuation readiness

`READY_WITH_RESOURCE_LIMITS`

## 20. Freeze-boundary verification

Frozen population, Paper-3 historical results, Paper-2, corrected engine,
S parameterization, claim boundary, blocked V2 stage and R1-R5.1 were not
modified. Only this new stage was registered additively.

## 21. Final status

`DONE_SLC_LIFECYCLE_VALIDATED`

## 22. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).

