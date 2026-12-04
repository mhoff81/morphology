# Data Dictionary (research stages 00–10)

Stage semantics for 00–06 are documented in the private
`erlking_mvp/paper3/DATA_DICTIONARY.md`. Frozen data for stages 00–09 lives in
the private product root `erlking_mvp/paper3/data/`; contracts live under
`research/morphology/contracts/`. Paths below are relative to that private data
root unless stated otherwise.

`<candidate_asset_id>` is the discovery-assigned candidate identity.

## data/06_onboarding/

| File | Description |
|---|---|
| `onboarding_handoff.csv` | Frozen per-candidate Population-0 → F01.5 handoff inventory. |
| `onboarding_handoff_manifest.json` | Handoff schema, population/scope/snapshot identities, hashes and hash semantics. |
| `SHA256SUMS` | Checksums for the handoff inventory and manifest. |
| `<candidate_asset_id>/onboarding_request.json` | Canonical F01.5 handoff request from `BridgeCandidate.to_onboarding_input()`. |
| `<candidate_asset_id>/onboarding_request.sha256` | Request checksum. |
| `<candidate_asset_id>/onboarding_context.json` | Authoritative candidate/source payload plus confidence/reason provenance. |
| `<candidate_asset_id>/stage07_status.json` | Stage-07 execution status: PENDING, RUNNING, COMPLETE, PARTIAL, NOT_ASSESSABLE or FAILED. |

`candidate_discovery_result_sha256` is the canonical bridge-candidate discovery
hash reconstructed from the frozen candidate row, all source mappings and the
frozen discovery snapshot source objects. `handoff_result_sha256` is the
deterministic per-candidate handoff hash. Neither hash includes timestamps,
paths, hostnames or execution order. Confidence and discovery reasons are
provenance only and never filter candidates.

## data/07_eligibility/

| File | Description |
|---|---|
| `eligibility_contract.json` | Versioned inclusion/exclusion rules. |
| `eligibility_results.csv` | Per-candidate eligibility decision and reason codes. |
| `included_bridges.csv` | Frozen included candidate set. |
| `excluded_bridges.csv` | Frozen excluded candidate set with reasons. |

Eligibility is frozen before measurement support. Included and excluded sets
must be disjoint and cover the frozen candidate population.

## data/08_measurement_support/<candidate_asset_id>/

| File | Description |
|---|---|
| `support_manifest.json` | Mask identities, CRS, grid, source references and hashes. |
| `support_mask.tif` | Measurement-support mask. |
| `guard_mask.tif` | Guard/exclusion mask. |
| `background_ring_mask.tif` | Background-ring mask. |

Masks are content-addressed and never derived from OCV outcomes. Contract
`paper3-measurement-support@1.0.0` uses a 2.0 m grid in the WGS 84 / UTM zone
implied by each footprint centroid, `ALL_TOUCHED` support rasterisation, a
30.0 m guard band and a 200.0 m background ring. The support, guard and ring
masks are disjoint uint8 GeoTIFFs; each manifest records the CRS, affine
transform, grid size, mask SHA-256 values, pixel counts, upstream eligibility
hashes and a canonical manifest SHA-256.

## data/09_analysis/

| File | Description |
|---|---|
| `morphology.csv` | Per-candidate morphology variables. |
| `ocv_timeseries.csv` | OCV time series per candidate/acquisition. |
| `persistence.csv` | Persistence metrics. |
| `analysis_dataset.csv` | Joined, analysis-ready dataset keyed by candidate identity. |

`morphology.csv` is long-format (`candidate_asset_id`, `corridor_id`, `metric`,
`value`, `unit`, `source`) with 15 metrics per included candidate. The analysis
dataset stores those metrics as canonical JSON in `morphology_variables` and
keeps the support-manifest and onboarding-geometry hashes beside them. OCV and
persistence tables are optional upstream inputs; when they are unavailable the
tables keep their declared header and the dataset records `NOT_AVAILABLE`.

## publication/

| Path | Description |
|---|---|
| `PUBLICATION_DATASET.json` | Public dataset identity, contracts, file hashes, counts and canonical publication hash. |
| `data/*.csv` | Publication-safe population, eligibility, morphology, OCV, persistence and flat analysis dataset. |
| `contracts/*.json` | Public study, eligibility and population-freeze projections. |
| `provenance/` | Artifact manifest, source registry, field lineage, validation report and SHA256SUMS. |
| `scripts/` | Standard-library public verifier and public analysis-dataset builder. |

The export is `PILOT` for the current C06-only population and `FINAL` only when
all six study corridors are frozen. Public files contain no private filesystem
paths or proprietary processing code. Unavailable measurements are blank with an
explicit `UNAVAILABLE` status, never zero.

## qa/

| Directory | Purpose |
|---|---|
| `qa/corridor_review/` | Route review before discovery. |
| `qa/candidate_review/` | Candidate/rejected-source review. |
| `qa/onboarding_review/` | Onboarding manifest and QA-visual review. |

## results/

| Directory | Purpose |
|---|---|
| `results/tables/` | Publication tables derived from frozen analysis data. |
| `results/figures/` | Publication figures. |
| `results/statistics/` | Statistical outputs and model diagnostics. |

## Freezing and identity rules

- Research stages read only frozen upstream artifacts from `data/`.
- Content hashes are SHA-256 over canonical content, not file paths.
- Changing content under an existing identity is a conflict; increment the
  version.
- A downstream stage records the upstream identity and hash it consumed.
- Do not edit a frozen artifact in place.
