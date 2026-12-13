# RAILWAY_V2_TARGETED_RECOVERY_EXECUTION_V1

Product-pinned execution of the frozen Railway V2 recovery workload using the validated sparse-capture materializer patch and the relocated analysis-stage inputs.

## 1. Input integrity

`PASS`; V2/V1/completion/integration/sparse/pinned/lifecycle/engine/Paper-2/claim/morphology/population inputs verified byte-for-byte.

## 2. Frozen recovery inventory

- Failed product jobs: 1190
- Support-cache product jobs: 591
- Deduplicated product jobs: 1781
- Support-cache observations: 5099

## 3. Integration patch and executable

- Patch SHA-256 `8e1e6897094c279ad837be38faeae0dc70d17f35585bcd78ea737bd3c925df24`; baseline materialize.go `d3582c593dc473ba72ee0947b9c17e7d71ed700726275914f5f03e6a10318b6f`
- Binary SHA-256 `9189f8b0f85a2d83945b4ac5ad270c926f667bd29632713151fe865979e0ffa3`

## 4. Startup gate

- Checks: {'product_pinned_source': True, 'corrected_support': True, 'echo_qualification': True, 'ocv_present': True, 'real_sparse_artifact': True, 'budget_ledger': True, 'safe_eviction': True, 'scientific_regression': True}

## 5. Execution

- Executed 5 of 1781 product jobs; 1776 remain unexecuted.
- OCV values recovered: 64
- Empty masks recovered: 80

## 6. Sparse evidence

- Artifacts 34; committed bytes 767,389 of 2,000,000,000; reservations 0.

## 7. Scientific boundary and limitations

- No final population P; no railway S; physical attribution remains NOT_ESTABLISHED.
- 1776 jobs remain pending; full source replay is limited by SLC eviction.

## 8. Final status

`DONE_PARTIAL_TARGETED_RECOVERY_EXECUTION`

## 9. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
