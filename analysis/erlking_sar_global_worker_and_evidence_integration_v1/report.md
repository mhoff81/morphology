# ERLKING_SAR_GLOBAL_WORKER_AND_EVIDENCE_INTEGRATION_V1

Final status: `DONE_GLOBAL_WORKER_EVIDENCE_INTEGRATION_WITH_LIMITATIONS`

## Worker overlap

- Compute: 8/8 active workers, 40 tasks.
- Persistence: 4/4 active workers, 236 tasks.
- Wall: 54.313 s vs 87.8 s baseline (1.62x).
- Peak process-tree RSS: 4,000,509,952 B.

## Parity

- 170/170 artifact files and 34/34 sparse artifacts byte-identical.
- Deterministic replay: True.
- Evidence index: Go-owned atomic update; Python sidecar serialized under the shared lock.

## Limitations

- Sparse-enabled C1 peak RSS rose to ~4.0 GB because observations now run concurrently; two products would approach the 8 GB RAM envelope.
- External Python processes can still bypass the shared evidence-index lock; the executor path itself is serialized.
- Only C1 was executed; C2 remains unauthorized.

C2 remains unauthorized.
