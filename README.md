# morphology

Research artifact repository for the Paper-3 morphology study. It consumes the
frozen candidate population produced by the private Paper-3 production
pipeline and covers onboarding, eligibility, measurement support and analysis.

## Repository boundary

Pipeline orchestration and execution scripts are **private**. They remain in
the Paper-3 product repository under `erlking_mvp/paper3/scripts/` (stages
`00`–`10`, including `02a`, `04a`, `05b`, `05c`, `07a`–`07c` and the
publication exporter `10_export_publication_dataset.py`). Frozen stage data
remains private under `erlking_mvp/paper3/data/`. This repository holds
research contracts, configuration, DB InfraGO sources, provenance, QA,
publication data and documentation.

Private scripts read and write this repository and the private data root
through configuration:

```bash
export PAPER3_RESEARCH_ROOT=/home/projects/research/morphology
# optional override; the default private data root is:
export PAPER3_DATA_ROOT=/home/projects/erlking_mvp/paper3/data
```

The research root is resolved from configuration; it is never added to
`sys.path` and no ERLKING implementation code is copied here.

## Layout

```text
morphology/
├── README.md
├── METHODS.md
├── PROTOCOL.md
├── DATA_DICTIONARY.md
├── CHANGELOG.md
├── config/
│   ├── corridors/                  corridor definitions
│   └── onboarding_pilot_v1.json    pilot selection contract
├── contracts/
│   ├── study_contract.json
│   ├── eligibility_contract.json
│   └── contract_registry.json
├── sources/
│   └── db_infrago/
│       ├── raw/                    original downloaded archive
│       ├── extracted/              archive members (including the bridge table)
│       ├── source_manifest.json
│       └── SHA256SUMS
├── qa/
│   ├── scope_buffer_review/
│   ├── final_population/
│   └── onboarding_pilot/
├── provenance/                     migration inventories and identity evidence
├── publication/                    controlled public export (stage 10)
└── results/
    ├── tables/
    ├── figures/
    └── statistics/
```

`<candidate_asset_id>` is a runtime identity, not a fixed directory.

## Private frozen data root

The frozen stage data (`00_source` through `09_analysis`, including onboarding
pilot/probe/archive directories) lives in the private product repository:

```text
erlking_mvp/paper3/data/
├── 00_source/
├── 01_corridors/
├── 02_scopes/
├── 03_discovery_snapshots/
├── 04_candidates/
├── 05_population_freeze/
├── 06_onboarding/
├── 06_onboarding_pilot_v1/
├── 06_onboarding_probe_v1/
├── 06_onboarding_c06_pilot_v1_archive/
├── 07_eligibility/
├── 08_measurement_support/
└── 09_analysis/
```

It is referenced by configuration and is not part of the public repository.

## Canonical identities

Canonical identities are content-derived and do not depend on the filesystem
location. The migrated frozen populations remain:

| Population | Candidates | Canonical SHA-256 |
| --- | ---: | --- |
| `population_freeze_v1` | 402 | `1038f2716ef69dd9dc5f5c481c7ac68356113562e1c21df00b2bd32f3232494e` |
| `population_freeze_c06_pilot_v1` | 147 | `aaa6292481de16df53c75387525e5037c5dce54a3c84847ff6cc0d43f231d317` |

See `contracts/contract_registry.json` and `provenance/` for file-level hashes
and the before/after relocation evidence.

## Current full run

Stages 06–10 have been run for the complete 402-candidate population across
all six study corridors:

- Stage 07 onboarding: 402 candidates, all `NOT_ASSESSABLE` offline, canonical
  geometry available for all 402.
- Stage 08 eligibility: 402 included, 0 excluded.
- Stage 09 measurement support: 402 candidates.
- Stage 10 analysis: 402 rows, 6,030 morphology records.
- OCV and persistence inputs were unavailable, so those tables are header-only.

The canonical `f01_5` geometry/manifest is promoted to the flat
`onboarding_geometry.geojson` and `onboarding_manifest.json` artifacts consumed
by stages 08–10. See `provenance/full_six_corridor_run.json`.

The controlled `publication/` export has been promoted to the verified FINAL
dataset (`paper3-publication-v1`): 402 candidates, 402 included, 0 excluded,
6,834 published morphology records, 402 referenced canonical geometry GeoJSON
files under `publication/geometry/`, and a `data/morphology_details.csv` link
to DB InfraGO bridge records (380 candidates matched within 50 m; 22 unmatched).

## Research workflow

```text
frozen candidate population (erlking_mvp/paper3/data/05_population_freeze)
  -> 07 onboarding
  -> 08 eligibility
  -> 09 measurement support
  -> 10 analysis dataset
  -> publication export -> publication/
  -> results/tables, figures, statistics
```

Corridor route and discovery scope are reviewed **before** candidate, OCV or
eligibility results are inspected. Candidate counts, SAR availability and OCV
values must never influence corridor resolution or scope construction.

## Discovery-buffer review gate

Before Stage 03, Paper 3 performs a geometry-only review of candidate
discovery buffers. The review uses the canonical US01.2.5 implementation for
all scope construction and writes only review artifacts under
`qa/scope_buffer_review/<corridor_id>/`.

The human-approved buffer is **250.0 m**. It is frozen in Study Contract
**1.1.0** with review SHA-256
`95674ed83b42e5e2e49d0de7359ed2fa377d634e623972180c6291e9a28053dc`.
The canonical C06 scope was generated from the contract without a manual
`--buffer-m` override and frozen with
`canonical_scope_id 34ddfe22f6fb343597f12290354eebe6a9e1060adcd0cf0e398498ff355d9313`.

Stage 03 is ready after the verified scope freeze.

## Configuration

The private scripts take explicit `--config` and `--data-root` paths and
default to the research root:

- study contract: `contracts/study_contract.json`
- corridor definitions: `config/corridors/*.json`
- data root: `erlking_mvp/paper3/data/` (private, `PAPER3_DATA_ROOT`)
- QA root: `qa/`

Production stages `00`–`10` live in `erlking_mvp/paper3/scripts/`. Stage 08
writes the frozen eligibility contract and sets, stage 09 writes
content-addressed support/guard/background masks, and stage 10 joins frozen
eligibility, support and morphology into the analysis dataset.

## Publication export (Paper-3 Stage 10 export)

`erlking_mvp/paper3/scripts/10_export_publication_dataset.py` verifies the
frozen population, candidate coverage, eligibility and analysis inputs, then
writes a self-contained public dataset under `publication/`. The export removes
private paths and internal processing detail, records public contracts, source
attribution, field lineage, byte hashes and canonical-content hashes, and runs
the public verifier plus the public analysis rebuild before atomic promotion.

```bash
python3 erlking_mvp/paper3/scripts/10_export_publication_dataset.py
python3 erlking_mvp/paper3/scripts/10_export_publication_dataset.py --execute
python3 publication/scripts/verify_dataset.py
python3 publication/scripts/build_analysis_dataset.py
```

The current export is the verified FINAL six-corridor dataset
(`paper3-publication-v1`): 402 population candidates, 402 included, 0 excluded,
6,834 published morphology records, 402 referenced geometry files with a
`geometry/INDEX.csv` mapping, and `data/morphology_details.csv` linking each
morphology record to the best DB InfraGO bridge match within 50 m. The earlier
published exports are preserved privately under
`provenance/publication_c06_pilot_v1_archive/`,
`provenance/publication_final_no_geometry_archive/`, and
`provenance/publication_final_geometry_only_archive/`.
The public verification and rebuild scripts use only the Python standard
library and need no proprietary package or network access.

## Publication boundary

`research/morphology/` is the research artifact repository, but not everything
under it is public. Only `publication/` is the controlled publication export
produced by the private exporter, together with explicitly approved research
documentation. Research data, contracts, sources, QA, provenance and private
configuration must not be published.

## Guardrails

- US01.2.0 resolves geometry and applies **no buffer**.
- US01.2.5 applies the configured discovery buffer exactly once.
- Do not inspect candidate, confidence, OCV or eligibility results while
  choosing a corridor route or scope.
- Do not edit frozen artifacts by hand. Re-run the producing stage with a new
  `scope_version` instead.
- Offline replay must reproduce the same identities and hashes without network
  access.
