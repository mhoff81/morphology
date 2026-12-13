# ERLKING_SAR_FULL_C1_BENCHMARK_V1

Final status: `DONE_FULL_C1_BENCHMARK_WITH_LIMITATIONS`

## Full C1

- 12/12 products terminal, 314 observations, 117 valid OCV, 138 empty masks, 255 sparse artifacts.
- Wall: 644.846 s; peak process-tree RSS: 5,378,686,976 B.
- Compute 8/8, persistence 4/4.
- Throughput: 66.99 products/hour, 1753.0 observations/hour.
- Ledger: 21,451,005 bytes of 2,000,000,000.
- Full replay: True.

## Limitations

- Phase-level timing was not separately instrumented; product wall time is measured end-to-end.
- Per-product peak RSS and peak temporary disk were not sampled individually; the benchmark reports the whole-run peak.
- 44d8fb33 scientific fields match the reference, but materialization_results.json differs in sparse selection metadata (169/170 files byte-identical).
- Full interruption/resume was not exercised inside this benchmark; crash-recovery tests cover the evidence transaction.
- Two-product RAM headroom is limited.

C2 remains unauthorized.
