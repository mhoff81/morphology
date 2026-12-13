# RAILWAY_SLC_PRODUCT_PINNED_SOURCE_RESOLUTION_V1

Implements PRODUCT_PINNED_SOURCE_V1: every Sentinel-1 burst source lookup
is bound to the exact product named by the frozen execution plan, so an
absolute burst ID that occurs in several products can no longer make the
resolver ambiguous. The previously blocked maximum product was then
materialized end to end and its temporary source payload evicted.

## 1. Files created

`code/run_pinned_materialization.py`, `code/build_v1.py`, `tests/`,
`results/` (durable scientific derivatives + measurements), `figures/`,
`provenance/`, and all required artifacts. Pinned resolver code:
`paper3/tools/go/cmd/paper3realslc/pinned_resolver.go` (+ collision tests).

## 2. Tests executed

- materializer: go test/race/vet pass=True
- engine: go test/race/vet pass=True
- s_param: go test/race/vet pass=True
- Collision regression A-F: True
- Paper-2 golden: True
- Lifecycle tests: True
- Morphology tests: True
- Stage tests: True
- git diff --check: research_morphology=PASS, observability_platform=PASS, erlking_mvp=PASS

## 3. Input integrity

`input_integrity = PASS`. Corrected engine,
S-parameterized engine, lifecycle, max-product stage, blocked V2, E2E,
claim boundary, frozen population and golden fixtures verified read-only.

## 4. Historical resolver path

- `materializer.retrieveSource` constructed a global
  `sentinel.NewCDSECatalogueResolver()` and called `SafeProvider.Resolve`.
- `SafeProvider.resolveBurst` queried the global CDSE `Bursts` catalogue by
  absolute burst id and required a single product; burst 12316985 exists in
  both `37fefbfc-9d0b-4018-a8e3-5654f7837396` (2026-01-03) and `3be4358c-e6ab-4b31-9c18-7b497830cbd8` (2026-12-03),
  so it failed closed with `SOURCE_IDENTITY_MISMATCH`.
- Defect: product identity was inferred from burst identity instead of
  being the primary lookup constraint.
- Fix: `paper3realslc` `main.go` calls
  `sentinel.SetPinnedSourceProduct(plan.SourceProductID)` before retrieval;
  `CDSECatalogueResolver.ResolveBurst` filters every catalogue burst result
  to the pinned product, so the provider only sees the pinned product and
  there is no cross-product fallback. The frozen `materialize.go` is
  unchanged.

## 5. Product-pinning contract

`PRODUCT_PINNED_SOURCE_V1` binds: source_product_id, product name, manifest
identity, acquisition id/timestamp, orbit direction, relative orbit,
polarization, subswath, measurement component identity, annotation identity
and burst identity. Missing fields fail closed or are NOT_ESTABLISHED.

## 6. Collision regression

- A: `TestPinnedFilterSelectsJanuary` pass=True
- B: `TestPinnedFilterSelectsDecember` pass=True
- C: `TestPinnedFilterNoFallback` pass=True
- D: `TestPinnedFilterOrderingIndependent` pass=True
- E: `TestPinnedFilterEmptyKeepsDefault` pass=True
- E2: `TestNewResolverCarriesPinnedProduct` pass=True
- F: `TestChannelPathsDuplicateAnnotationFailsClosed` pass=True
- Same burst id in two products is resolved strictly by the pinned plan;
  ordering never decides; absent pinned product never falls back.

## 7. Measurement component binding

- Components selected from the pinned product manifest by swath/polarization
  linkage, not filename substring or archive order.
- Measurement files verified: 3

## 8. Annotation binding

- Annotations are read from the pinned product manifest; paths are anchored
  under the pinned product root.
- Annotation files verified: 3

## 9. Burst resolution

- Planned bursts: 8; resolved only inside the
  pinned product's validated channel contexts.

## 10. Cache identity

Staging path is `<staging-root>/<source_product_id>/<member>` and the local SAFE store
is rooted at the pinned product directory. Burst id alone is never a key.

## 11. Execution-plan validation

- Status: `PLAN_VALID`; consumers 27;
  bursts 8; issues []

## 12. Go worker integration

Existing SAR_IO/OCV_COMPUTE/PERSISTENCE workers preserved; no new worker
architecture. The pinned identity flows from the plan to the SAR_IO worker.

## 13. Max-product scientific reproduction

- Product: `37fefbfc-9d0b-4018-a8e3-5654f7837396`
- Status: SUCCESS (results MATERIALIZED, rc 0)
- Consumers reconciled: 27 / 27
- Fresh observations: 26; masks 26; supports 26
- OCV available 9; empty masks 15; not assessable 3
- One consumer is terminal `NOT_ATTEMPTED` (geometry/channel mismatch),
  not a resolver failure.

## 14. Resource measurements

- Peak staging: 4306916456 B
- Peak temp: 5170231544 B
- Peak workspace: 165132747 B
- Peak output: 698112462 B
- Peak RSS HWM: 6623864 kB
- Minimum free: 7376007168 B (reserve maintained)
- Evicted: True (slc_bytes_after_eviction 0)

## 15. Temporary lifecycle validation

- Shared-product premature cleanup: CLEANUP_DEFERRED
- Final cleanup: CLEANED
- Resume after eviction: ALREADY_EVICTED
- Backpressure pause/resume: True/True

## 16. Scientific regression

- Fresh vs frozen mask/support/window/A/D/F/gamma2 parity: 26/26 (mismatches 0)
- Paper-2 golden unchanged: True
- Corrected S NOT_ASSESSABLE observations: 26
- P forced: 0 (P not assessed for incomplete single-product series)
- Missingness preserved: True

## 17. Deterministic replay

- Two replay digests identical: True
- Replay pass count: 26 (not applicable: 1)

## 18. Remaining limitations

- One consumer remains `NOT_ATTEMPTED` (observation geometry/channel
  mismatch) and is preserved as a typed terminal state.
- P is not assessed from this single product's incomplete series; it was
  not forced.
- Capacity/concurrency remains single source product; full population is
  not executed.

## 19. Freeze-boundary verification

Frozen population, historical Paper 3, Paper-2, corrected scientific
engine, S parameterization, claim boundary, lifecycle, max-product audit,
blocked V2 and R1-R5.1 unchanged. The only implementation change is the
scoped source resolver (new `pinned_resolver.go`, resolver binding in
`materialize.go` and its collision tests).

## 20. Final status

`DONE_PRODUCT_PINNED_RESOLUTION_VALIDATED`

## 21. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).

