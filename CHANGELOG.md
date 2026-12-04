# Changelog

All notable changes to this research workspace are recorded here.

## [Unreleased]


### Paper-3 transient SAR vertical-slice pilot

- Verified the frozen morphology sample (238 assets) and the frozen 24-month
  observation plan (25,887 acquisitions) without mutation.
- Verified the Paper-2 reference regression: 142/142 rows PASS with zero
  numerical difference for A, D, F, S, n_masked, n_band, components, masks,
  gamma2 and P.
- Processed the frozen 6-asset / 72-acquisition vertical slice across ARCH,
  PLATE_GIRDER, BEAM, FRAME, TRUSS and BOX_GIRDER, including 68 single-burst
  and 4 multi-burst observations.
- Persisted 72 echo observations, 70 grids, 76 burst-provenance rows and the
  per-asset bridge summary; A/D/F/S, gamma2 and P finalization VERIFIED.
- Deleted all transient Sentinel-1 payloads after commit: 272,101,568 bytes
  deleted, 0 bytes remaining.
- Found and fixed one critical determinism defect: the derived
  `processing_result_id` was covered by its own canonical observation hash, so
  every resume changed all 72 canonical hashes. The token is now excluded from
  the canonical payload, report identity excludes wall-clock timing, and
  idempotent deletion preserves the original deletion timestamp. Two
  consecutive resumes now reproduce byte-identical scientific CSVs and stable
  canonical hashes. See
  `qa/observations/echo_hash_determinism_fix_v1.json`.
- Final report:
  `qa/observations/paper3_transient_pilot_final_report_v1.md`.
  VERTICAL-SLICE: VERIFIED; 72-ASSET PILOT: READY; 238-ASSET FULL RUN: BLOCKED.
  The frozen 72-asset pilot selection required by the release gate is not
  present in the workspace, so no 72-asset subset was fabricated.

### Full six-corridor stage 06–10 run

- Verified the existing final P0 freeze (402 candidates) without rewriting it.
- Ran stage 07 offline onboarding for all 402 candidates across all six
  corridors. All runs completed as `NOT_ASSESSABLE` for SAR-dependent stages;
  canonical geometry is available for every candidate.
- Promoted the canonical `f01_5` geometry and manifest to the flat artifacts
  consumed by stages 08–10.
- Froze eligibility for the full population: 402 included, 0 excluded.
- Built measurement support for all 402 candidates.
- Built the analysis dataset: 402 rows and 6,030 morphology records.
- Added final-union layout support to stages 08 and the publication exporter.
- Promoted the verified FINAL publication export to `publication/`
  (`paper3-publication-v1`, 402 candidates, 0 excluded, 6,834 published
  morphology records) and included the 402 referenced canonical geometry
  GeoJSON files plus `geometry/INDEX.csv`. Added
  `data/morphology_details.csv`, which left-joins every morphology record to
  the best DB InfraGO bridge match within 50 m (380 candidates matched,
  22 unmatched). Earlier exports are archived under `provenance/`.

### Frozen data returned to the private product root

- Moved `research/morphology/data/` back to `erlking_mvp/paper3/data/`
  byte-for-byte.
- Preserved 3,533 files and 12 symlink targets; all file hashes and both
  canonical population identities are unchanged.
- Private scripts resolve the data root through `PAPER3_DATA_ROOT` and fall
  back to `erlking_mvp/paper3/data/`; contracts, configuration, QA, DB InfraGO
  sources, provenance and publication remain in `research/morphology/`.

### Full research-data migration

- Moved the complete Paper-3 research data tree (`00_source`–`09_analysis`) to
  `research/morphology/data/` byte-for-byte, including the frozen P0 and C06
  pilot populations and all onboarding, eligibility, support and analysis
  artifacts.
- Moved corridor definitions to `config/corridors/`, the study and eligibility
  contracts to `contracts/`, and added `contracts/contract_registry.json`.
- Moved final-population and onboarding-pilot QA outputs into `qa/`.
- Added `sources/db_infrago/` with the original Mobilithek archive, extracted
  DB InfraGO tables, `source_manifest.json` and `SHA256SUMS`.
- Added before/after SHA-256 inventories and a byte-for-byte relocation map
  under `provenance/`.
- Kept all execution scripts private under `erlking_mvp/paper3/scripts/`; the
  publication exporter and its tests were returned to the private product
  repository. No script source was added to this repository.

### Data and script relocation

- Moved `scripts/02a_review_scope_buffers.py` and `scripts/07_run_onboarding.py`
  to `paper3/scripts/`.
- Moved `paper3/data/00_source`–`paper3/data/06_onboarding` into this
  repository under `data/`, so all Paper-3 data (stages 00–09) lives here.
- Updated `paper3` script defaults and the `02a`/`07` path resolution to read
  and write this repository's `data/` and `qa/` directories.

### Added

- Stage 07 handoff: frozen `06_onboarding/onboarding_handoff.csv` binding all
  147 C06 pilot candidates to the canonical 250 m scope identity, resolved
  corridor, discovery source snapshot and per-candidate discovery hash.
  Materialized canonical `BridgeCandidate.to_onboarding_input()` requests,
  hash semantics and a deterministic 12-candidate technical pilot contract.
- Stage 08 eligibility: versioned geometry-readiness contract and frozen
  `07_eligibility/` results, included and excluded bridge sets. 146 C06 pilot
  candidates are included; the one ambiguous discovery candidate is excluded.
- Initial repository scaffold: `config/`, `data/00_source` through
  `data/09_analysis`, `scripts/01`–`10`, `qa/` and `results/`.
- Study contract template with versioned stage contracts and freeze rules.
- Six external corridor-definition templates:
  `P3-C01-SIEGEN-HAGEN`, `P3-C02-LAHNTALBAHN`, `P3-C03-VOGTLAND`,
  `P3-C04-HOELLENTALBAHN`, `P3-C05-RENDSBURG`,
  `P3-C06-HANNOVER-WUERZBURG`.
- Protocol, data dictionary and methods documentation.
- Stage-runner skeletons with declared inputs, outputs and freeze gates.
- `scripts/00_build_network_snapshot.py` is executable and builds the
  relation-aware frozen snapshot reproducibly.
- `scripts/01_resolve_corridors.py` resolves corridors offline from the
  frozen snapshot, writes the flat corridor artifacts, verifies checksums and
  replays the result before promotion.
- `scripts/02_build_scopes.py` builds the spatial discovery scope from the
  frozen corridor result with an explicit research buffer, verifies the
  handoff, checks the effective polygon and replays the scope.

### Discovery-buffer review

- Added `scripts/02a_review_scope_buffers.py`, a geometry-only review of
  100 m / 250 m / 500 m candidates built exclusively through US01.2.5.
- Added review artifacts under
  `qa/scope_buffer_review/P3-C06-HANNOVER-WUERZBURG/`.
- Recommended 250 m; human approval recorded 2026-11-20T13:53:38Z.
- Study Contract updated to 1.1.0 with approved `buffer_m = 250.0` and the
  anti-bias declarations preserved.
- Canonical C06 scope generated without a `--buffer-m` override, verified and
  replayed offline; spatial-scope decision provenance frozen.
- Stage 03 released: READY.

### Repository split

- Moved stages 00–06, `config/`, and `data/00_source`–`data/06_onboarding`
  into `paper3/`.
- Kept stages 07–10 and `data/07_eligibility`–`data/09_analysis` in
  `research/morphology/`.
- Added `paper3/README.md` and `paper3/DATA_DICTIONARY.md`.

### Added in the C06 freeze

- `scripts/00_build_network_snapshot.py`: relation-aware OSM snapshot
  extractor preserving member ways/nodes, OSM versions, tags, node sequences,
  relation/route membership and provenance.
- Frozen `P3-C06-Hannover-Wuerzburg/` bundle for OSM relation `3134282` (Neubaustrecke
  Hannover–Würzburg).
- `data/00_source/P3-C06-HANNOVER-WUERZBURG/` source definition, snapshot and
  snapshot manifest.
- `data/01_corridors/P3-C06-HANNOVER-WUERZBURG/` resolved corridor, source
  manifest, canonical result and checksums.
- `paper3-network-corridor-station-approach@1.0.0` contract: 300 m station
  snap and single-component anchor resolution.
- Verified offline replay of the frozen C06 snapshot.

### Notes

- Corridor definitions are templates until stable OSM source IDs, relation IDs
  and required way IDs are supplied.
- The C06 definition is intended for the Hannover–Würzburg ICE/NBS alignment;
  `allowed_route_ids` and/or `required_source_ids` must identify that physical
  line explicitly.
- Measurements, tables and statistics are not populated yet.
