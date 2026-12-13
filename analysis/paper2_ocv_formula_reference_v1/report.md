# PAPER2_OCV_FORMULA_REFERENCE_V1

Independent scientific formula specification, reference implementation and validation for the Paper-2 P and S definitions. All frozen research inputs were read-only; no canonical OCV, population, mask, support, Paper-3 result or Go source was modified.

## 1. Paper-2 source verification

- Published PDF: `paper2_rs-11612080_v1.pdf`, 24 pages, SHA-256 `1d45973c006344f55dd0c31cb617608f2734a4342d13832c7db0736c59e3228e`.
- DOI: `10.21203/rs.3.rs-11612080/v1`.
- Published code archive: Zenodo `10.5281/zenodo.23915367`, SHA-256 `4edcaa2cd554de212412dfb554da2eb5f6263ca1649a583ae261bb1299af82a1`.
- `bautzen_ocv_masks.py` in the archive is byte-identical to the frozen Paper-2 contract (`9c63b5e89e1f51255c66f8e950bdb506da05f8be90de8cce292028a34ab796a7`).
- The article text defines P and S descriptively (Table 1, Sections 3.3/3.4, Appendix A) but publishes no numbered P or S equation. The exact operator is fixed by the published code archive and the companion framework paper.

## 2. Exact P formula

`P(d) = mean_{p in m_d} freq[p]`, with

`freq[p] = (1/n_used) * sum_{d in D_majority} m_d[p]`, `n_used = |D_majority|`.

`D_majority` is every eligible materialized date of the series whose full-chip shape is the majority shape. Eligible empty masks remain in `n_used` and contribute zero; their own P is null. Unavailable observations are excluded, not treated as zero.

Equation reference: no numbered equation is published. Source: Table 1 (page 4), Section 3.4 (page 5), and published `add_persistence`.

## 3. Exact S formula

`S = hypot(centroid_row - band_peak_row, centroid_col - band_peak_col)`.

The band is the fixed 3 x 9 deck band at the chip anchor (`(rows//2, cols//2)`); the peak is the brightest pixel inside that band only; the centroid is the mean of the qualified mask cells. Equation reference: no numbered equation is published. Source: Table 1 (page 4), Appendix A (page 17), and published `date_mask`.

## 4. P denominator semantics

The Paper-2 denominator is the number of eligible majority-shape dates, including empty-mask dates. The historical Go denominator is `len(accepted)`, the number of available non-empty compatible masks. In the frozen audit this changes 3211 of 3558 P observations.

## 5. Empty versus unavailable masks

`ELIGIBLE_EMPTY_MASK` is a valid zero contribution and stays in `n_used`; `UNAVAILABLE_OBSERVATION` is excluded from the temporal set; `INELIGIBLE_OBSERVATION` is excluded; a non-majority shape is excluded from `n_used` and receives P=null.

## 6. S band-peak convention

Paper 2 uses `BAND_PEAK`. The historical profile `PEAK_MEDIAN_NUMPY_V1` uses `GLOBAL_WINDOW_PEAK` over the measurement-support scan. The critical fixture S02 puts a larger maximum outside the band: Paper-2 S is 0, the historical global-peak S is 5.656854, and the historical full pipeline gives 1.

## 7. Independent Python reference

`code/paper2_p_reference.py`, `code/paper2_s_reference.py` and `code/reference_contracts.py` implement the operators without importing or calling historical Go code.

## 8. Golden fixture results

- 15 P fixtures (P01-P15) and 12 S fixtures (S01-S12), all synthetic mathematical inputs.
- Every expected value is a recorded manual analytical derivation; the Python reference meets every expectation.

## 9. Historical Go differences

- P differential rows: 40, differing values: 6, maximum |difference|: 0.666667.
- S differential rows: 12, differing values: 1, maximum |difference|: 5.656854.
- Differences are confined to the historical available-only denominator, the support/global-window mask domain and the global-window peak convention.

## 10. Historical P sensitivity

- 3558 P observations, 3211 changed under the Paper-2 denominator.
- Mean |difference| over changed values: 0.071288; over all observations: 0.064335.
- Maximum |difference|: 0.613636.
- Verified from the existing audit CSV; canonical P was not recomputed.

## 11. Historical S sensitivity

- `SENSITIVITY_STATUS = NOT_QUANTIFIED`. The audit records S as FORMULA_DIFFERENT but provides no per-observation S difference. No full railway S recomputation was performed.

## 12. Independent validation

- Method A/B all match: P=True, S=True.
- Method C critical S02 distinction: True.
- Python/Go agreement is not treated as proof of correctness; the manual derivation is the authority.

## 13. Reprocessing acceptance gates

G1-G10 are defined in `reprocessing_acceptance_contract.json`. The pilot itself is not implemented.

## 14. Freeze-boundary verification

- Population canonical recomputed: `55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5` (match: True).
- Audit canonical: `d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290`.
- Historical Paper-3 canonical (declared by frozen r5 manifest): `52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d`.
- No frozen artifact was written. New artifacts are confined to this stage directory.

## 15. Final status

`DONE_PAPER2_FORMULA_REFERENCE_VALIDATED`

## 16. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
