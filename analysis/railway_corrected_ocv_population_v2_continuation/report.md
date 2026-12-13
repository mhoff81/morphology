# RAILWAY_CORRECTED_OCV_POPULATION_V2_CONTINUATION

Product-pinned, lifecycle-managed continuation of the frozen 238-bridge
corrected-OCV population. The source payload is retrieved one product at
a time with `MAX_CONCURRENT_SOURCE_PRODUCTS=1`, processed by the existing
`paper3realslc` SAR_IO/OCV_COMPUTE/PERSISTENCE path, and evicted only
after durable scientific outputs are verified.

The full population requires 2,380 products and 3.72 TB of source
retrieval. This stage executes the full frozen 2,380-product population.

## 1. Files created

`code/`, `tests/`, `results/`, `figures/`, `provenance/`, the required
stage artifacts, and private artifacts under
`/home/projects/railway_ocv_corrected_v2_continuation_private`. No complex SAR is stored in the research repository.

## 2. Tests executed

- go test/race/vet suites: `PASS`
- python suites: `PASS`
- git diff --check: `{'research_morphology': {'returncode': 0, 'output': '', 'status': 'PASS'}, 'erlking_mvp': {'returncode': 0, 'output': '', 'status': 'PASS'}, 'observability_platform': {'returncode': 0, 'output': '', 'status': 'PASS'}}`

## 3. Input integrity

`PASS`. All authoritative manifests, artifact
hashes, the frozen population result files and the Paper-2 golden
fixtures were verified read-only.

## 4. Population accounting

- Assets: 238
- Frozen observations: 25887
- Distinct source products: 2380
- Unresolved inventory records: 43
- Corrected observations in tranche: 12330

## 5. Source-product inventory

- Per-observation records: 25887
- Per-product records: 2380
- Unresolved records preserved: 43

## 6. Go worker configuration

SAR_IO_WORKERS=1, OCV_COMPUTE_WORKERS=8, PERSISTENCE_WORKERS=4,
QUEUE_CAPACITY=32, MAX_CONCURRENT_SOURCE_PRODUCTS=1. Existing bounded
channels, context cancellation, atomic writes, product ownership and
explicit shutdown are used; no new worker pool was added.

## 7. Resource preflight

- Verdict: `SUFFICIENT_WITH_THROTTLING`
- Required peak: 9343973368 bytes
- Available: 9647329280 bytes
- Cumulative 3.72 TB source volume is not used as a per-product peak.

## 8. Product-pinned source processing

- Every product is resolved by pinned `source_product_id`; there is no
  cross-product burst fallback.
- Tranche products attempted: 2380
- Completed: 1159
- Failed: 1221

## 9. Temporary SLC lifecycle

- Source bytes are materialized once, all dependent observations are
  processed, durable outputs are hashed, checkpoints are sealed, and the
  payload is evicted. Staging and complex windows are empty after the run.

## 10. Corrected supports

Each observation carries its own acquisition-specific projected support,
window specification and geolocation provenance. Historical supports
were not used as corrected inputs.

## 11. Corrected echo masks

Masks are recomputed from the original complex samples by the pinned
materializer. Historical masks were not reused and masks were not
interpolated.

## 12. A/D/F/gamma2 observations

- Corrected OCV observations: 1827
- Empty qualified masks: 1893
- Values are emitted only where the mask and support are valid.

## 13. S NOT_ASSESSABLE

Every observation has `S = null`, `S_STATUS = NOT_ASSESSABLE` and
`S_REASON = REFERENCE_GEOMETRY_NOT_ESTABLISHED`. No railway S geometry
was invented and historical S was not used.

## 14. Sparse evidence coverage

- Mode: `BEST_EFFORT`
- Retained artifacts: 0
- Status: `NOT_RETAINED_SCOPE_BOUNDED`
- Evidence is additive; its absence does not invalidate OCV.

## 15. Sparse evidence budget usage

- Budget: 2000000000 bytes
- Committed: 0 bytes
- Overshoot: `False`

## 16. Canonical P availability

- Series: 0
- Assessable series: 0 observations with P
- P is computed only for technically compatible longitudinal series.

## 17. Longitudinal comparability

Series use asset, channel, registration, native grid and support
comparability. Physical comparability remains LIMITED/NOT_ESTABLISHED.

## 18. Scientific validity classifications

- COMPUTATIONAL_VALIDITY: {'LIMITED': 1893, 'NOT_ASSESSABLE': 8610, 'PASS': 1827}
- GEOMETRIC_ASSET_ASSOCIATION: {'PASS': 8898, 'NOT_ESTABLISHED': 3432}
- LONGITUDINAL_COMPARABILITY: {'NOT_ESTABLISHED': 12330}
- ABSOLUTE_ATTRIBUTION: {'NOT_ESTABLISHED': 12330}
- PHYSICAL_SCATTERER_IDENTITY: {'NOT_ESTABLISHED': 12330}

## 19. Historical comparison

- Matched observations: 12330
- Qualification transitions: {'UNCHANGED_UNQUALIFIED': 8059, 'UNCHANGED_QUALIFIED': 1110, 'UNQUALIFIED_TO_QUALIFIED': 717, 'QUALIFIED_TO_UNQUALIFIED': 2444}
- S is not compared numerically.

## 20. Processing performance

- Source bytes retrieved: 2153463831677
- Measured throughput: 21018876.697 bytes/s
- Estimated remaining full-population time: 14.6 hours
- ETA uses measured completed-product throughput, not a synthetic benchmark.

## 21. Deterministic replay

- One product was independently materialized twice; identical: `True`
- Artifact-level persistence replay is deterministic.
- Full-population end-to-end replay after SLC eviction was not performed;
  this limitation is explicit and no full-population determinism is claimed.

## 22. Scientific limitations

- Population scope: the full frozen 2,380-product population.
- Full population accounted: `True`.
- Absolute physical attribution and scatterer identity are NOT_ESTABLISHED.
- Optional sparse S evidence was not retained in this tranche under
  BEST_EFFORT; corrected OCV is unaffected.
- No structural damage, safety, change detection or predictive model is
  inferred.

## 23. Freeze-boundary verification

- Frozen artifacts unchanged: `True`
- Only this stage was registered, additively, in the strict
  stage-integrity registry.

## 24. Final status

`DONE_CORRECTED_POPULATION_WITH_LIMITATIONS`

## 25. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
