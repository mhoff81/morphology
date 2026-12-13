# RAILWAY_OCV_R1_R4_PRETEST_V1

Read-only R1-R4 analytical pretest against a frozen snapshot of sealed
corrected V2 observations while the full V2 population continues.
All numerical outputs are DIAGNOSTIC_ONLY.

## 1. Files created

`code/`, `tests/`, `results/`, `figures/`, `provenance/`, the required
stage artifacts and the immutable snapshot in
`results/snapshot_observations.json`.

## 2. Tests executed

- Stage/morphology/R1-R4 suites: `PASS`
- R1/R4 functional tests: PASS; R2/R3 functional tests PASS
- R2/R3 freeze-boundary tests fail only because the strict registry
  includes the mutable running V2 stage; this limitation is recorded.

## 3. Input integrity

`PASS`. Frozen canonical hashes, the preserved
historical Paper-3 hash and the Phase-A source were verified read-only.

## 4. Snapshot watermark

- Snapshot timestamp: `2026-12-09T08:21:59Z`
- V2 products completed at watermark: 692
- V2 current product: `52689ac1-793f-4bb3-bcd8-bd707cb556f4`

## 5. Snapshot isolation

Only sealed scientific checkpoints and terminal failure checkpoints
present at the watermark were used. In-progress results without a
sealed checkpoint were excluded. No V2 file or lock was modified.

## 6. Included products and observations

- Included materialized products: 594
- Included terminal-failure products: 97
- Included observations: 6251
- Excluded in-progress products: 0

## 7. Population accounting

- Assets: 238
- Frozen observations: 25887
- Source products: 2380
- Unresolved: 43
- Processing pending: 18483

## 8. Schema compatibility

`READY_WITH_COMPATIBILITY_CHANGES`. The corrected schema supplies acquisition,
support, mask, A/D/F/gamma2, S status, P status, validity and
provenance. S is null and P is pending; adapters are required and
nulls are never converted to zero.

## 9. Dimension eligibility

- A: 947 eligible observations across 194 assets
- D: 947 eligible observations across 194 assets
- F: 947 eligible observations across 194 assets
- Gamma2: 947 eligible observations across 194 assets
- S: NOT_ASSESSABLE, excluded from numerical R2-R4.
- P: pending finalization; historical P is not substituted.

## 10-13. R1-R4 readiness

- R1: `READY_WITH_COMPATIBILITY_CHANGES`
- R2: `READY_WITH_COMPATIBILITY_CHANGES`
- R3: `READY_WITH_COMPATIBILITY_CHANGES`
- R4: `READY_WITH_COMPATIBILITY_CHANGES`

## 14. P-series readiness

- Candidate series: 0
- Status: `PENDING_FINALIZATION`
- Zero assessable P series does not imply absence of persistence.

## 15. Missingness

- Group totals: {'OPERATIONAL_MISSINGNESS': 20703, 'SCIENTIFIC_MISSINGNESS': 1003, 'STRUCTURAL_NOT_ASSESSABLE': 30188}
- Operational, scientific and structural missingness are separate.

## 16. Partial-population bias

- Completed observations: 7404
- Pending observations: 18483
- Max class-proportion gap: 0.024644
- Only frozen inventory covariates were used.

## 17. Required compatibility changes

- R1: corrected status adapter and processing-pending separation.
- R2: exclude S; treat P as pending unless finalized; apply validity eligibility; preserve asset-level weighting.
- R3: exclude S outcome; use A/D/F asset-level outcomes; update freeze-boundary test expectations for new registry stages.
- R4: exclude S; treat P as pending; classify partial snapshots as partial series.

## 18. Deterministic replay

- Two analytical replays from the same frozen snapshot: `True`
- The live V2 snapshot was not re-read for determinism.

## 19. Freeze-boundary verification

- Frozen inputs unchanged: `True`
- Included sealed artifacts unchanged: `True`
- Only this pretest was registered additively.

## 20. Final status

`DONE_R1_R4_PRETEST_WITH_LIMITATIONS`

## 21. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
