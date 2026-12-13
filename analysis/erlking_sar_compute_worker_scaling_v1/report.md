# ERLKING_SAR_COMPUTE_WORKER_SCALING_V1

**Final status: `DONE_C1_COMPUTE_SCALING_MEASURED_C2_AWAITING_APPROVAL`**

## Step 1 — C1 with 3 compute workers (executed)
- Settings: MAX_CONCURRENT_SOURCE_PRODUCTS=1, COMPUTE=3, PERSISTENCE=4, SAR_IO=1.
- 12/12 products terminal, 0 failures.
- Wall 870.682 s (8-worker: 808.146 s; +7.7%).
- Peak process-tree RSS 3237478400 B (8-worker 5038764032 B; -35.7%).
- Max per-product RSS 3196485632 B; max per-product temp 5022317565 B.
- Compute peak active: 3; persistence peak: 3.
- Admission: memory backpressure 0, rejected 0; disk backpressure 0, rejected 0.

## Parity (preserved)
- Scientific identical vs 8-worker: 12/12.
- Sparse identical vs 8-worker: 12/12; artifact hash set identical: True.
- Frozen C1 count parity: 12/12.

## Interpretation
- Scaling model T = S + C/k over the 8->3 step: compute-equivalent 300.2 s,
  serial-equivalent 770.6 s. The small slowdown means observation compute
  is not the dominant cost; source retrieval/IO and per-burst work dominate.
- 3 workers trade ~7.7% wall time for ~35.7% lower peak RSS.

## Step 2 — C2 with 3 workers (NOT executed)
- No explicit C2 test authorization; state `AWAITING_C2_APPROVAL`.
- Projection only: two 3-worker products need 8589934592 B RAM vs 12342939648 B available
  (`ADMISSIBLE`); disk 12348030976 B vs 12819238912 B.
- C2 remains locked; first tranche must be two small products after authorization.
