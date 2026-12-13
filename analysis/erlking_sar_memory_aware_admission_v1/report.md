# ERLKING_SAR_MEMORY_AWARE_ADMISSION_V1

**Final status: `DONE_MEMORY_AWARE_ADMISSION_CALIBRATED_AND_LOCKED`**

C2 stays locked; no C2 execution.

## Envelope calibration (12 measured products)
- Memory: max 5259927552 B (+10%, 256 MiB rounding) -> **5905580032 B** (was 4000509952).
- Disk: max 5022317565 B (+10%, 256 MiB rounding) -> **5637144576 B** (was 4470000000).
- RAM admission now subtracts the safety reserve; shared grid reservations unchanged (once per burst, shared by observations).

## Ledger byte difference explained
- Formula: `artifact + support_json + checkpoint + 5120`.
- Our 255 entries reconcile exactly to 3529466 B
  (685512 artifact + 1217309 support +
  321045 checkpoint + 1305600 allowance), 0 mismatches.
- C1's 21,451,005 B implies ~75 KB/entry support/checkpoint payload; artifact
  bytes and counts are deterministic and unchanged. Original support tree deleted.

## Deterministic ledger accounting
- Ledger digest identical across run1, replay and calibrated run.
- Index digest identical; 255/255 artifact hashes identical; 0 reconciliation mismatches.

## C1 parity preserved with calibrated envelopes
- 12/12 products; scientific 12/12, sparse 12/12, C1 counts 12/12.
- Calibrated run: 808.146 s, peak tree RSS 5038764032 B, 0 backpressure/rejections.

## C2 plan (measured, no execution)
- Two products require 12884901888 B RAM vs 12527656960 B available -> LIMITED.
- Two products require 12348030976 B disk vs 12856913920 B available -> ADMISSIBLE.
- Classification: **C2_RESOURCE_LIMITED**; keep C2 locked.
