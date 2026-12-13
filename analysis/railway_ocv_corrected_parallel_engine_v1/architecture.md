# RAILWAY_OCV_CORRECTED_PARALLEL_ENGINE_V1 — Architecture

## Scope

The corrected engine implements the published Paper-2 `PAPER2_P_V1` and
`PAPER2_S_V1` operators and a bounded, deterministic acquisition pipeline. It
is isolated versioned Go code (`code/`, module `railwayocv`). It does not add
population selection or analysis to observability-platform and does not modify
the historical `paper3realslc` implementation.

## Three bounded pools

1. **SAR_IO** (`SARWorkers`, default 4) — one unit per acquisition: source
   identity verification, bounded complex SAR retrieval, annotation loading,
   native window materialization, private cache management. Transient failures
   are retried with bounded backoff; deterministic invalidity is not retried.
2. **OCV_COMPUTE** (`ComputeWorkers`, default 8) — one unit per acquisition:
   acquisition-specific support validation, qualified echo-mask generation,
   `PAPER2_S_V1`, and observation provenance. Support mismatch fails closed with
   `SUPPORT_ACQUISITION_MISMATCH`. A, D, F and gamma2 are frozen dimensions and
   are not recomputed or redefined here.
3. **PERSISTENCE** (`PersistWorkers`, default 4) — one unit per asset and
   compatible SAR channel: series completeness and compatibility checks, then
   `PAPER2_P_V1`. P is never computed inside an acquisition worker.

Stages are connected by bounded channels (`QueueCapacity`, default 32). Every
goroutine has a bounded lifetime tied to `context.Context` and a `sync.WaitGroup`;
workers are explicitly shut down and the suite includes a goroutine-leak test.

## Persistence barrier

Persistence begins only after every required acquisition job has reached a
terminal state (`SUCCESS_NONEMPTY`, `SUCCESS_EMPTY`, `UNAVAILABLE`,
`INELIGIBLE`, `FAILED`). A series containing `FAILED` is `NOT_ASSESSABLE`; failed
jobs are counted, never treated as unavailable or silently dropped. Acquisitions
are ordered by `(timestamp, acquisition_id, job_id)`.

## Determinism

Acquisition and persistence job identities are SHA-256 over length-prefixed
identity fields with no volatile timestamps or worker order. Series aggregation
sorts deterministically; P frequency is order-independent. The determinism CLI
runs the same synthetic population twice with different worker counts and
reversed input order and compares job identities, checkpoints and series
digests.

## Checkpoint / resume

Each terminal acquisition writes a sealed checkpoint binding job identity,
source identity, contract version, annotation and geometry identity, output
artifact hash and completion status. Resume verifies the self-hash, output
artifact hash, all identities and contract version, then **revalidates the
recorded support against the current acquisition context**. A checkpoint can
never bypass support validation; stale or tampered checkpoints are rejected and
the job is recomputed.

## Immutable outputs

Completed series artifacts are written atomically with exclusive-create
semantics. An existing artifact is accepted only when bytes are identical;
otherwise the write fails rather than overwriting. Checkpoints are atomically
replaced.
