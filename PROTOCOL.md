# Study Protocol

## 1. Objective

Define a reproducible, source-traceable and auditable railway-corridor
population for the Paper-3 morphology study, then derive bridge
candidates, measurement-support masks and analysis variables without allowing
candidate or observability results to influence corridor selection.

## 2. Study unit and identifiers

- Study unit: a versioned railway corridor.
- Corridor identity: `scope_id` + `scope_version`.
- Resolved route identity: `resolved_corridor_id` from the network-corridor
  resolver.
- Candidate identity: `candidate_asset_id`.
- Every identifier is stable, content-derived where required, and never derived
  from a filename, display name, output path or execution timestamp.

## 3. Stage order

Stages are executed in strict order. A downstream stage may only read a frozen
upstream artifact.

| Stage | Private script root | Script | Output |
|---|---|---|---|
| 00 | `erlking_mvp/paper3/scripts/` | `00_build_network_snapshot.py` | frozen network snapshot |
| 01 | `erlking_mvp/paper3/scripts/` | `01_resolve_corridors.py` | `railway_source.geojson`, source manifest |
| 02 | `erlking_mvp/paper3/scripts/` | `02_build_scopes.py` | canonical + effective discovery scope |
| 03 | `erlking_mvp/paper3/scripts/` | `03_discover_bridges.py` | bridge candidates and rejected source objects |
| 04 | `erlking_mvp/paper3/scripts/` | `04_assign_confidence.py` | candidate confidence |
| 05 | `erlking_mvp/paper3/scripts/` | `05_record_reasons.py` | candidate reasons |
| 06 | `erlking_mvp/paper3/scripts/` | `06_freeze_population.py` | frozen candidate population |
| 07 | `erlking_mvp/paper3/scripts/` | `07_run_onboarding.py` | per-candidate onboarding artifacts |
| 08 | `erlking_mvp/paper3/scripts/` | `08_apply_eligibility.py` | inclusion/exclusion decisions |
| 09 | `erlking_mvp/paper3/scripts/` | `09_build_measurement_support.py` | support/guard/background masks |
| 10 | `erlking_mvp/paper3/scripts/` | `10_build_analysis_dataset.py` | analysis tables |
| 10-export | `erlking_mvp/paper3/scripts/` | `10_export_publication_dataset.py` | publication-safe public dataset |

Frozen data is written under the private product root
`erlking_mvp/paper3/data/`. Contracts, configuration, QA, provenance and
publication artifacts are written under `research/morphology/`. The research
root is resolved through `PAPER3_RESEARCH_ROOT` and the data root through
`PAPER3_DATA_ROOT`; neither is added to `sys.path`.

## 3.1 Discovery-buffer review gate

Paper 3 selects the spatial discovery buffer before bridge discovery. The
geometry-only review compares 100 m, 250 m and 500 m candidates constructed by
US01.2.5 and records a recommendation in `qa/scope_buffer_review/`. Candidate
population, bridge counts, morphology distributions, SAR and OCV results are
prohibited inputs.

The approved buffer is **250.0 m** (Study Contract 1.1.0, approval recorded
2026-11-20T13:53:38Z, review SHA-256
`95674ed83b42e5e2e49d0de7359ed2fa377d634e623972180c6291e9a28053dc`). The
canonical C06 scope is frozen and verified; Stage 03 is ready.

## 4. Freeze gates

A stage may proceed only when the previous stage's artifacts are frozen and
verified:

1. corridor route reviewed before candidates are inspected;
2. scope frozen before bridge discovery;
3. candidate population frozen before onboarding;
4. eligibility frozen before measurement support;
5. analysis dataset built only from frozen eligibility and support artifacts.

Each freeze records the upstream identities, SHA-256 digests and the producing
contract versions.

## 5. Corridor definition rules

- Definitions are external JSON data under
  `research/morphology/config/corridors/`; no Paper-3 corridor ID or coordinate
  is hard-coded in product logic.
- Start and end anchors are exactly one each; via anchors are ordered and
  identity-bearing.
- Stable source identities are preferred over names. Display names are
  presentation only.
- Required source IDs, allowed relation IDs and allowed route IDs are explicit
  constraints, not hints.
- For a specific physical line (for example the Hannover–Würzburg ICE/NBS),
  constrain the OSM relation/way IDs; via anchors alone may follow a parallel
  classic route.
- Live captures must be frozen before authoritative resolution. Offline replay
  must require no network.

## 6. Prohibited inputs

Corridor resolution and scope construction must not inspect:

- bridge or tower candidate counts or geometry;
- discovery confidence or reasons;
- F01.5 onboarding results;
- Sentinel-1 availability, SAR geometry, OCV, LOS/EAS;
- condition, damage or observability classifications.

## 7. Ambiguity and failure

- Multiple equally admissible anchors: `AMBIGUOUS_ANCHOR`.
- Multiple equal-cost routes without explicit evidence: `AMBIGUOUS_ROUTE`,
  preserving the alternatives.
- Disconnected anchors: `ROUTE_NOT_CONNECTED`; never fabricate a connecting
  segment.
- Missing or incompatible snapshots: `SOURCE_UNAVAILABLE`,
  `SOURCE_SNAPSHOT_MISMATCH` or `SOURCE_SCHEMA_UNSUPPORTED`.
- A failed stage leaves the previous frozen artifact untouched.

## 8. Review gates

- `qa/corridor_review/`: visual and tabular review of the resolved route before
  scope construction.
- `qa/candidate_review/`: review of candidate and rejected source objects.
- `qa/onboarding_review/`: review of onboarding manifests and QA visuals.

Reviews are recorded as files with the reviewed identity and reviewer notes.
A review does not change a frozen identity; it either accepts it or triggers a
new version.

## 9. Reproducibility

- Same definition + same frozen snapshot + same routing contract + same
  resolver version must produce the same route, source IDs, ordering, geometry
  hash and canonical result hash.
- Same inputs must produce byte-identical GeoJSON, manifests and checksum
  files.
- Offline replay must reproduce the same identities and hashes without network
  access.

## 10. Change control

Any change to a corridor definition, network snapshot, routing contract,
scope contract, discovery contract or resolver version creates a new identity.
Intentional changes require a new `scope_version` or contract version. Never
edit a frozen artifact in place.
