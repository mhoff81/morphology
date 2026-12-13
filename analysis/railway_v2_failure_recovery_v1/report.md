# RAILWAY_V2_FAILURE_RECOVERY_V1

Forensic failure analysis and bounded selective recovery for finalized V2.
The finalized V2 stage remains immutable. All numerical outputs are DIAGNOSTIC/RECOVERY evidence, not final Paper-3 findings.

## 1. Files created

`code/`, `tests/`, `results/`, `figures/`, `provenance/` and the required recovery artifacts.

## 2. Tests executed

- recovery: 26 passed, 0 failed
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

`PASS`. Finalized V2 canonical and all frozen stages verified; V2 remains FINALIZED.

## 4. Final population reconciliation

- 238 assets, 25,887 observations, 2,380 products; 1,159 materialized, 1,221 terminal failures; 12,330 corrected observations, 1,827 OCV; 13,514 unavailable, 43 unresolved; 0 P, 0 sparse evidence.

## 5. Failure taxonomy

- SOURCE_IDENTITY_MISMATCH: 16
- SOURCE_RETRIEVAL_FAILED: 85
- SOURCE_UNAVAILABLE: 1
- UNKNOWN_FAILURE: 8
- RESOURCE_LIMIT_EXCEEDED: 1111

## 6. Root causes

- 1,111 disk-capacity failures: execution resource cascade after failed working roots exhausted free disk.
- 71 CDSE 500 and 13 credential failures: transient source access.
- 16 source-identity mismatches: burst absent from the pinned product; no substitution.
- 8 empty-stderr failures: unresolved.

## 7. Recoverable products

- Verified recoverable products: 1196
- Bounded batch selected: 4

## 8. Source access findings

- Bounded batch source retrieval used product-pinned plans; no substitute products or global burst lookup.

## 9. Support failure findings

- Support/acquisition mismatch: 5178
- Cause: support cache key omits acquisition/annotation identity.
- Probe fix: 1 mask/0 OCV before; 12 masks/6 OCV after isolation.

## 10. OCV availability findings

- OCV computed: 1827; empty masks: 1893; incomplete support: 2045; support mismatch: 5178.

## 11. Zero-P root cause

- V2 used 1,827 AVAILABLE masks only; excluded 1,893 eligible empty masks and grouped by acquisition-specific support SHA.
- Corrected cohort/grouping produces 20 assessable P series.

## 12. Zero-S-evidence root cause

- `SIDECAR_NOT_INVOKED`; sparse capture is not wired into the pinned materializer. Sparse evidence remains optional and zero.

## 13. Verified implementation defects

- D1_SUPPORT_CACHE_ACQUISITION_MISMATCH: CONFIRMED
- D2_P_GROUPING_AND_EMPTY_COHORT: CONFIRMED
- D3_DISK_CAPACITY_CASCADE: CONFIRMED
- D4_SPARSE_SIDECAR_NOT_INVOKED: CONFIRMED_NOT_EXECUTED

## 14. Implementation changes

- New bounded recovery orchestration with empty read-only support index and fresh support output.
- Terminal failed-root cleanup and disk preflight in recovery driver.
- New P recovery cohort and pilot-contract grouping; Paper-2 formula reused unchanged.

## 15. Targeted recovery plan

- Recoverable: 1196; selected batch: 4; planned not executed: 1192.

## 16. Bounded recovery results

- 35d827ba-cbea-40bb-afff-4311bab1c4c6: RECOVERED (None)
- 9484cbcc-c1d0-48d8-0de6-0107564e5922: RECOVERED (None)
- 9bbb6f6c-4322-476e-bb54-415ee43748fb: RECOVERED (None)
- 78ab2894-15db-4fe1-b45d-3c7abd8ae9ab: RECOVERED (None)
- 4cca80d6-9dbb-4f8e-bd05-47ca61f1b089: RECOVERED (None)

## 17. Selective recovery results

- Recovered observations added/upgraded: 65
- New from failed products: 53; upgrades: 12; conflicts: 0

## 18. Recovered population coverage

- assets: 238
- frozen_observations: 25887
- source_products: 2380
- original_valid_observations: 12330
- newly_recovered_observations: 53
- remaining_unavailable_observations: 13461
- remaining_scientific_exclusions: {'no_qualified_echo': 1893, 'incomplete_support': 2045, 'support_acquisition_mismatch_not_recovered': 5167, 'support_not_attempted_not_recovered': 1387}
- remaining_terminal_failures: 1217
- recovered_terminal_failures: 4
- assessable_p_series: 20
- p_observations_defined: 27
- empty_observations_in_p_denominator: 3733
- sparse_evidence_coverage: 0
- assets_with_corrected_ocv_original: 204
- assets_with_corrected_ocv_recovered_only: 2
- assets_with_corrected_ocv_after_recovery: 206
- full_scientific_availability_claimed: False

## 19. Scientific regression

- Paper-2 golden P: True / reference parity True
- OCV/P/S formulas unchanged; golden fixtures unchanged.

## 20. Deterministic replay

- P recovery digest: `71e8086f62459447475a5d59d57c57ea0cb00ce7b74f0f66d2f7e7a8d340f38c`
- Probe/batch replay: {'product_id': '35d827ba-cbea-40bb-afff-4311bab1c4c6', 'compared_observations': 12, 'identical': True}
- Full source replay after eviction was not performed; documented.

## 21. Remaining limitations

- Only a bounded representative subset of the 1,196 verified recoverable products was reprocessed.
- P recovery covers the existing corrected V2 mask cohort and recovered masks; unavailable products remain unavailable.
- Sparse evidence remains zero under BEST_EFFORT; sidecar not invoked.
- No full end-to-end source replay after SLC eviction; P and selection determinism are validated separately.
- S remains NOT_ASSESSABLE; physical attribution remains NOT_ESTABLISHED.

## 22. Freeze-boundary verification

- V2 canonical unchanged: `4eee89e7d4db5e2d9247593c4586d6ca8f9ee185e0fef70b961f383aa2fd4d16`; V2 state FINALIZED; no active exception; frozen inputs unchanged.

## 23. Final status

`DONE_V2_FAILURE_RECOVERY_PARTIAL`

## 24. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
