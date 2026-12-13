# PAPER3 CORRECTED OCV POPULATION — GLOBAL BLOCKER RESOLVED

Status: `RESOLVED`

The former blocker (`FROZEN_RUNNER_SINGLE_CHANNEL_ONLY`, mixed channel plan)
was resolved operationally by extending `paper3realslc` to retrieve one source
product once and process every exact frozen `(subswath, polarization)` channel
in isolation.

The pre-fix blocker record and partial-run checkpoint are preserved unchanged in
`accounting/historical_partial_run_ec433af/` (canonical partial-run SHA-256
`ec433af292d6ee3a2644aeade738fd923d7ad46cebd38f0167919d6f32366511`).

Multi-channel 10-product validation: `PASS`
New validation manifest SHA-256:
`07ea1c1ba342b6eb15435a9579828c89926dfb0aaeb76b5b65ed29010e6a7bab`

The formerly blocked multi-channel product
`0080190b-7c62-4293-8737-6aaf767ce4b2` resumed and materialized as IW1/VV +
IW3/VV with 21/21 observations reconciled and one final source eviction.

The full 2,380-product population remains resumable from durable per-product
checkpoints.
