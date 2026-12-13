# ERLKING_SAR_C2_RECOVERY_LARGER_PAIR_V1

**Status: `DONE_RECOVERY_LARGER_PAIR_VALIDATED`**

## Authorization
Limited to one larger pair from the frozen operational workload; no blanket approval of all 20.

## Calibration (max 1)
- 4e316472-a9f6-4589-b8da-cc14943285ae: 32.497 s, peak 1312276480 B, temp 2323078007 B.
- 57b8a39c-8aa2-4963-b7a5-94bef8f6cb75: 36.71 s, peak 2159075328 B, temp 1991105932 B.

## Concurrent pair (max 2, compute 3, persist 4, sar_io 2)
- Wall 39.702 s; peak process-tree RSS 2914955264 B.
- Overlap 36.08 s of 39.55 s (91.2%); both active.
- Compute peak 3, persistence peak 3; backpressure 0; disk preflight PASS.
- Pair speedup 1.74x (this pair only; not generalized).

## Parity
Scientific and sparse parity PASS for both products vs independent single-product replay;
pair sparse artifacts match the calibration subset (4).

## Scope limits
Further pairs and the remaining workload were not executed and require separate approval.
This speedup is not a recovery-wide guarantee.
