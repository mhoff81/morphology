# RAILWAY_V2_TARGETED_RECOVERY_COMPLETION_V1

Bounded completion of the remaining targeted recovery. Finalized V2 and partial recovery V1 remain immutable.

## 1. Files created

`code/`, `tests/`, `results/`, `figures/`, `provenance/` and all required completion artifacts.

## 2. Tests executed

- completion: 25 passed, 0 failed
- paper2: 46 passed, 0 failed
- lifecycle: 18 passed, 0 failed
- pinning: 7 passed, 0 failed
- sparse: 30 passed, 0 failed
- morphology: 14 passed, 0 failed
- go materializer: PASS
- go engine: PASS
- go s_param: PASS
- go sparse: PASS
- `git diff --check`: PASS

## 3. Input integrity

`PASS`. Finalized V2 `4eee89e7d4db5e2d9247593c4586d6ca8f9ee185e0fef70b961f383aa2fd4d16` and V1 `5223ac8e7635485abd66be817d30bc02b614860c85bf0851efe738f13591ae5c` verified; V2 FINALIZED, V1 FROZEN.

## 4. Recovery inventory

- Remaining recoverable products: 1190
- Remaining support-cache mismatch observations: 5099
- Exact product/observation identities stored; aggregate counts are not used as job identities.

## 5. Product dependency deduplication

- Failed product jobs: 1190
- Support-cache product jobs: 591
- Overlap: 0
- Deduplicated product jobs: 1781

## 6. Support-cache correction

- Acquisition/annotation-aware empty read index used; no annotation-mismatched reuse; projection mathematics unchanged.

## 7. Product recovery

- 6f2e6a7b-1cde-4ff6-8702-231c1c15afe9: RECOVERED (None)
- 44e2536f-2846-4045-9f53-d7a0ac7b90f0: RECOVERED (None)

## 8. Resource and cleanup validation

- Preflight verdict: PASS; failed roots retained: 0. Live free-disk measurement is in `resource_preflight.json`.

## 9. Go worker configuration

SAR_IO=1, OCV_COMPUTE=8, PERSISTENCE=4, QUEUE=32, MAX_CONCURRENT_SOURCE_PRODUCTS=1; existing workers only.

## 10. Bounded recovery results

- Batch products: 4; recovered: 4; failed: 0.
- Sparse-capture gate not passed: sidecar not integrated; full expansion not authorized.

## 11. Full targeted recovery results

- Full remaining product/support recovery was not executed. Exact remaining jobs are preserved in `recovery_inventory.json`.

## 12. Corrected supports

- Support products in batch: [{'product_id': '045c0cee-2cef-4375-9635-0d2143799a52', 'observations': 40, 'support_mismatch_before': 34, 'masks_recovered': 34, 'ocv_recovered': 14, 'slc_bytes_after_eviction': 0}, {'product_id': '24e69fb4-6ebe-4c7e-a1b8-479c0673b36a', 'observations': 40, 'support_mismatch_before': 34, 'masks_recovered': 33, 'ocv_recovered': 16, 'slc_bytes_after_eviction': 0}]; observations 80; OCV recovered 30.

## 13. Corrected masks

- Masks recovered in support batch: 67.

## 14. Corrected OCV availability

- New recovered observations: 91; OCV recovered in support/product batch: 30.

## 15. Sparse S-evidence coverage

- 0 artifacts; sidecar not integrated; S remains NOT_ASSESSABLE; no S calculated.

## 16. Population reconciliation

- Original V2 observations: 12330; prior recovered: 65; new recovered: 11; remaining unavailable: 13503; remaining terminal failures: 1219.

## 17. P finalization readiness

- Cohort: {'eligible_observations': 3837, 'nonempty_masks': 1882, 'eligible_empty_masks': 1955, 'assets': 221, 'acquisitions': 1310}.
- Final population P not calculated; prior V1 technical P is not promoted to final P.

## 18. Scientific regression

- Paper-2 golden: True; formulas and golden fixtures unchanged.

## 19. Deterministic replay

- P cohort digest: `c34605de9bb1a341fc42ed2de8491c0ff04627bfdb1754d9120e40b90da1bf2d`; full source replay not performed; V1 probe/batch replay remains the source-level evidence.

## 20. Remaining limitations

- Only a bounded completion batch was executed; 1,190 recoverable products and most support-cache observations remain.
- Sparse evidence sidecar is not integrated; sparse gate failed.
- Final population P was not calculated; only the cohort was prepared.
- No full source replay after SLC eviction; only V1 source-level probe/batch determinism is available.
- S remains NOT_ASSESSABLE; physical attribution NOT_ESTABLISHED.

## 21. Freeze-boundary verification

- V2 `4eee89e7d4db5e2d9247593c4586d6ca8f9ee185e0fef70b961f383aa2fd4d16` FINALIZED unchanged; V1 `5223ac8e7635485abd66be817d30bc02b614860c85bf0851efe738f13591ae5c` FROZEN unchanged; no active exception; unknown directories fail closed.

## 22. Final status

`DONE_PARTIAL_TARGETED_RECOVERY`

## 23. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
