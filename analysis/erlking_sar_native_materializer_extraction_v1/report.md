# ERLKING_SAR_NATIVE_MATERIALIZER_EXTRACTION_V1

Final status: `DONE_NATIVE_MATERIALIZER_EXTRACTION_WITH_LIMITATIONS`

## Native integration

- `erlking/sar/materializer` is an importable Go library.
- `sar-executor` calls it in-process; no paper3realslc child.
- Observation compute: 40 tasks on the global compute pool, peak 1 of 8.
- Persistence: 236 tasks on the global persistence pool, peak 1 of 4.
- C1 peak process-tree RSS: 2,003,079,168 B; wall 87.774 s.
- 170/170 artifact files and 34/34 sparse artifacts byte-identical.
- Legacy CLI parity: True.
- Two native replays are byte-identical.

## Limitations

- The historical CLI still contains a frozen copy of the old pipeline solely to satisfy Paper-2 frozen input hashes; the active CLI is a thin library caller.
- Sparse evidence is still written by the validated Python sidecar; Go serializes it under the shared index lock, but external Python writers could bypass the lock.
- Only C1 was executed; C2 remains unauthorized.

C2/C3/C4 and production deployment remain unauthorized.
