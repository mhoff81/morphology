# RAILWAY_SLC_MAX_PRODUCT_CAPACITY_VALIDATION_V1

Validates the largest frozen railway Sentinel-1 SLC product against the
temporary SLC lifecycle and resource model. The actual 4.307 GB product
payload was retrieved, SHA-256 verified and evicted. The frozen
materializer could not re-derive masks from fresh source because the same
absolute burst ID is present in a second product, so its global resolver
refused with a source-identity ambiguity. Fresh corrected mask/support/
OCV derivation could therefore not be executed. The frozen consumer
artifacts were inventoried, but 9 of 27 carry a historical S value, so the
corrected S NOT_ASSESSABLE contract is NOT established for this product.

## 1. Files created

- Product: `37fefbfc-9d0b-4018-a8e3-5654f7837396`
- `code/run_max_product.py`, `code/run_payload_capacity.py`,
  `code/build_v1.py`, `tests/`, plus all required artifacts and figures.

## 2. Tests executed

- engine: pass=True
- s_param: pass=True
- Paper-2 golden: True
- Lifecycle cleanup tests: True
- Morphology tests: True
- Stage tests: True
- git diff --check: research_morphology=PASS, observability_platform=PASS, erlking_mvp=PASS

## 3. Input integrity

`input_integrity = PASS`. Lifecycle stage, blocked
V2, corrected engine, S-parameterized engine, end-to-end SLC validation,
claim boundary, frozen population and golden fixtures verified read-only.

## 4. Selected maximum product

- Product: `37fefbfc-9d0b-4018-a8e3-5654f7837396`
- Source bytes: 4306916456
- Expected maximum: 4306916456 (match=True)
- Frozen status: MATERIALIZED

## 5. Product consumer inventory

- Consumers: 27 (frozen expected 27)
- Bursts: 8
- Mask status: {'AVAILABLE': 9, 'INCOMPLETE_MEASUREMENT_SUPPORT': 2, 'NOT_ATTEMPTED': 1, 'NO_QUALIFIED_ECHO': 15}
- OCV status: {'NOT_ASSESSABLE': 3, 'NOT_AVAILABLE': 15, 'PARTIALLY_AVAILABLE': 9}

## 6. Resource preflight

- Required peak: 5447767144 bytes
- Measured free/available capacity: see `resource_preflight.json`.
- Status: `SUFFICIENT_WITH_THROTTLING`

## 7. Go worker configuration

SAR_IO_WORKERS=1, OCV_COMPUTE_WORKERS=8, PERSISTENCE_WORKERS=4,
QUEUE_CAPACITY=32, MAX_CONCURRENT_SOURCE_PRODUCTS=1.

## 8. Real source retrieval

- S3 access via stored AWS credentials; product online in CDSE.
- Frozen materializer attempt: `SOURCE_IDENTITY_MISMATCH` (ambiguous
  catalogue burst source; same absolute burst ID in a 2026-12-03 product).
- Full payload retrieved and verified: 4306916456 bytes, all SHA-256 match.
- No packaged SAFE archive downloaded.

## 9. Peak disk usage

- Peak staging: 4306916456 B
- Peak local storage: 4374025320 B
- Minimum free: 8328077312 B
- Reserve maintained; payload evicted and free space restored.

## 10. Peak memory usage

- Peak RSS (retrieval process): 15428 kB
- Go materializer memory limit: 6 GiB (not exercised to full processing
  because source resolution failed closed before decode).

## 11. Product ownership

- Consumers tracked: 27
- Premature cleanup refused: CLEANUP_DEFERRED
- Final cleanup: CLEANED

## 12. Scientific processing

- Fresh support/mask/OCV derivation from source was blocked by the frozen
  resolver ambiguity (no consumer was materially processed in this stage).
- Frozen consumer artifacts were inventoried; 9 of 27 carry a historical S
  value, so the corrected S NOT_ASSESSABLE contract is NOT established.

## 13. Durable artifact commit

- No fresh scientific durable artifacts could be committed because
  materialization was blocked; the verified payload measurement and frozen
  consumer inventory are retained. No raw SAR was stored in the repository.

## 14. Temporary source eviction

- Evicted: True
- Eviction verified: True
- Released bytes: 4306916456

## 15. Checkpoint/resume

- Interrupted state: INTERRUPTED_RECOVERABLE
- Resume after eviction: ALREADY_EVICTED
- Resume does not reprocess: True

## 16. Backpressure

- Paused when reserve threatened: True
- Resumed when safe: True

## 17. Scientific regression

- Paper-2 golden: True
- Frozen consumer count: 27
- Corrected S NOT_ASSESSABLE established: False
- Frozen consumers carrying historical S: 10
- Fresh corrected re-materialization: BLOCKED (source-identity ambiguity).
- Scientific regression is therefore NOT established for this product.

## 18. Deterministic replay

- Two engine replays identical: True
- Matches frozen E2E run: True

## 19. Capacity decision

`MAX_PRODUCT_VALIDATED_WITH_LIMITS` (storage/capacity only)
- Scientific materialization completed: False
- Blocked reason: SOURCE_IDENTITY_MISMATCH: catalogue burst source is ambiguous (same absolute burst ID in a second product); frozen materializer refused before decode

## 20. V2 continuation readiness

`NOT_READY`

## 21. Freeze-boundary verification

Frozen population, historical Paper 3, Paper-2, corrected engine, S
parameterization, claim boundary, lifecycle stage, blocked V2 and R1-R5.1
were not modified. Only this stage was registered additively.

## 22. Final status

`BLOCKED_SOURCE_ACCESS`

## 23. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).

