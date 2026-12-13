# RAILWAY_S_SPARSE_INTENSITY_EVIDENCE_V1

Compact, lossless, acquisition-specific sparse intensity evidence for possible future railway S research. Only exact measurement-support cells are stored. Railway S remains `NOT_ASSESSABLE`; no S geometry is defined and no S is computed. No SAR was downloaded and the 238-bridge population was not reprocessed.

## 1. Files created
`code/` (format, decoder, ledger, retention, preflight, builder), `tests/`, `results/`, `figures/` (6), `provenance/`, and all required artifacts.

## 2. Tests executed
- sparse stage tests: True
- scientific regression all pass: True
  - sparse_tests: True
  - morphology_paper2_tests: True
  - lifecycle_pinned_tests: True
  - go_test: True
  - go_test_race: True
  - go_vet: True
  - sparse_go_test: True
  - sparse_go_test_race: True
  - sparse_go_vet: True

## 3. Input integrity
`PASS`. All authoritative manifests and artifacts verified read-only.

## 4. Execution mode
`EVIDENCE_MODE = BEST_EFFORT`, frozen before processing; no mode switching.

## 5. Independent scientific statuses
OCV_COMPUTATION_STATUS, S_STATUS and S_EVIDENCE_STATUS are independent. Evidence failure never invalidates OCV; S stays NOT_ASSESSABLE.

## 6. Sparse evidence contract
`S_REFERENCE_SPARSE_EVIDENCE_V1`: exact support cells, mandatory identities, no burst-only or filename-based identity.

## 7. Coverage limitations
Retained domain = EXACT_MEASUREMENT_SUPPORT_CELLS; future reference coverage is CONDITIONAL and requires exact set containment. Railway S reference is NOT_ESTABLISHED.

## 8. Durable support dependencies
Exact support-cell coordinates are embedded in every artifact (independent reconstruction fallback); the authoritative support reference, SHA-256 and retention guarantee are recorded. Support copies are deduplicated by SHA-256.

## 9. Support eligibility
Valid non-empty, valid empty, incomplete, invalid and source-unavailable are distinguished. An empty support yields a metadata record only, never usable intensity evidence.

## 10. Intensity semantics
|z|^2 = I^2 + Q^2 for CInt16 I/Q, exact uint32 LE. No amplitude/log/dB/normalized/clipped substitution and no lossy quantization.

## 11. Validity encoding
One validity bit per support cell (LSB-first, row-major sorted) plus a 2-bit status for invalid cells distinguishing INVALID_SAMPLE from MISSING_SAMPLE. Valid zero intensity is explicit (validity=1, intensity=0).

## 12. Artifact format
Versioned deterministic binary: HEADER, canonical metadata, delta-ULEB128 coordinates, uint32 intensity array, validity bitmap, invalid status, and SHA-256 integrity. No volatile timestamps.

## 13. Transactional budget ledger
Budget 2000000000 bytes. States RESERVED/WRITTEN/VERIFIED/COMMITTED/ROLLED_BACK, flock-serialized file ledger. Committed 287704 bytes; no in-memory-only authority.

## 14. Deduplication
Same evidence ID and SHA reuses the existing artifact without double counting; same ID with a different SHA fails closed.

## 15. Full-population storage preflight
- LOWER: 187,710,446 bytes
- EXPECTED: 202,025,957 bytes
- MAX OBSERVED: 764,110,388 bytes
- CONSERVATIVE UPPER: 1,382,939,123 bytes

## 16. Deterministic retention policy
Seeded stratified round-robin by SHA-256 priority over asset, morphology, length, geometry, product availability and temporal strata. No OCV, P or intensity value is used.

## 17. Global resource preflight
Verdict `PASS`; expected peak 5,552,025,957 bytes, within measured local capacity. Source concurrency remains 1.

## 18. Existing Go worker integration
Evidence capture is an additive sidecar to OCV_COMPUTE: a Go sparse capture primitive reuses the existing worker code path and writes only after OCV values are computed. No worker pool was added and no PERSISTENCE worker retrieves SLC.

## 19. Durable commit and SLC eviction
Evidence is reserved, written, verified, committed and checkpointed before any source eviction; scientific outputs are committed first and evidence failure is independent in BEST_EFFORT mode.

## 20. Checkpoint/resume
Scientific and evidence checkpoints are separate; resume verifies both, reconciles the ledger and rejects stale or tampered evidence.

## 21. Independent decoder
True — decoder does not import the writer and verifies header, identities, ordering, intensity, validity and SHA-256.

## 22. Real-SLC validation
Validated against retained full-window real-SLC intensity evidence for three acquisitions, small/medium/large supports, an empty support, a shared source product and different annotations. Exact numerical equality required. Raw complex windows were evicted; no re-download was performed.

## 23. Scientific regression
Observation and mask hashes unchanged: True. All test suites pass: True. No OCV formula or P value changed.

## 24. Storage measurements
Sparse artifacts total 47,247 bytes versus 519,380,828 bytes of full windows (0.000091 fraction).

## 25. Full-population feasibility
`FEASIBLE_WITH_LIMITATIONS`. Complete 238-bridge evidence coverage is not claimed; a frozen BEST_EFFORT retention policy is the budget guard.

## 26. Deterministic replay
`PASS` — two independent replays produced identical evidence identities, artifact hashes, index and committed bytes.

## 27. Scientific limitations
- The retained support domain is not an approved railway S reference geometry.
- Exactness is validated against retained validated full-window intensity; raw complex windows are no longer retained.
- Corrected supports do not exist yet, so guaranteed full retention is not established.
- No structural damage, safety, change detection or predictive model is inferred.

## 28. Freeze-boundary verification
Frozen population, Paper 3, R1-R5.1, Go scientific code, S parameterization and the full-window format were not modified. Intensity arrays remain outside the research repository.

## 29. Final status
`DONE_SPARSE_EVIDENCE_WITH_LIMITATIONS`

## 30. Canonical result SHA-256
See `manifest.json` (`canonical_result_sha256`).
