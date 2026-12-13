# ERLKING_SAR_EVIDENCE_OWNERSHIP_REFACTOR_V1

Final status: `DONE_EVIDENCE_OWNERSHIP_REFACTOR_VALIDATED`

## Ownership

- Go owns ledger, publication, index, checkpoint and recovery.
- Python producer writes only a staging artifact and returns metadata.
- Index lock is never held during Python artifact generation.

## C1

- Wall: 53.163 s; peak process-tree RSS: 3,884,003,328 B.
- Compute 8/8, persistence 4/4.
- 170/170 scientific files and 34/34 sparse artifacts byte-identical.
- Ledger committed: 775,032 bytes of 2,000,000,000.
- Crash recovery, idempotency and cross-process reconciliation pass.

C2 remains unauthorized.
