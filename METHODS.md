# Methods

## 0. Repository boundary

Corridor resolution, discovery-scope construction, bridge discovery,
confidence, reasons, population freeze, onboarding, eligibility, measurement
support, analysis and publication export (stages 00–10) are implemented by the
private Paper-3 scripts in `erlking_mvp/paper3/scripts/`. Frozen research data
for stages 00–09 remains in the private product repository under
`erlking_mvp/paper3/data/`. Contracts, configuration, DB InfraGO sources, QA,
provenance and publication artifacts live in this repository. This repository
contains no execution scripts and copies no ERLKING implementation code.

## 1. Corridor resolution (US01.2.0)

Input: an external `NetworkCorridorDefinition` and a frozen network snapshot.

Method:

1. validate the definition (exactly one start and end anchor, ordered vias,
   explicit network filter and constraints);
2. verify the frozen snapshot SHA-256 and schema;
3. admit only source objects allowed by the versioned network filter
   (`railway=rail` in contract v1);
4. construct a deterministic graph from canonically sorted source objects;
5. resolve anchors by stable source identity, then network node, then
   coordinate within the versioned snap tolerance;
6. solve the ordered anchor sequence with geodesic edge cost;
7. enumerate equal-cost alternatives explicitly;
8. prefer explicit relation/route evidence only when the contract permits;
   otherwise fail with `AMBIGUOUS_ROUTE`;
9. preserve every contributing source object and its traversal order;
10. emit a canonical `LineString`/`MultiLineString` in EPSG:4326 with a
    content-derived corridor identity.

The resolver applies no buffer and does not inspect candidates, SAR or OCV.

For a named physical line such as the Hannover–Würzburg ICE/NBS, the definition
must constrain the relation/way IDs (`allowed_route_ids`,
`required_source_ids`). Via anchors alone do not guarantee the high-speed
alignment where parallel classic routes exist. The C06 definition uses OSM
relation `3134282` (Neubaustrecke Hannover–Würzburg) for this purpose.

## 2. Spatial discovery scope (US01.2.5)

Input: the resolved corridor geometry and a caller-supplied buffer.

Method:

1. preserve the corridor geometry as `source_geometry`;
2. transform to a deterministic local metric CRS;
3. apply the configured buffer exactly once;
4. canonicalise and hash the effective scope geometry;
5. freeze the source/effective geometry, scope contract and identities.

The scope never discovers assets and never chooses its buffer from candidate
counts.

## 3. Bridge discovery (US01.2.1)

Input: the frozen effective scope and a frozen source snapshot.

Method: enumerate source-qualified railway bridges, preserve raw claims,
group physical assets deterministically, record rejected source objects, and
freeze the candidate population with source/geometry hashes.

## 4. Discovery confidence (US01.2.3)

Input: the frozen candidate population.

Method: evaluate explicit evidence states (stable identity, geometry validity,
scope intersection, asset tags, optional metadata, grouping evidence) under a
versioned confidence contract. Confidence is descriptive, not a probability
unless the contract says so.

## 5. Discovery reasons (US01.2.4)

Input: the frozen candidate population and confidence results.

Method: record typed reason codes and evidence for inclusion, ambiguity,
rejection and missing evidence. Reasons are traceable to source fields and
upstream stages.

## 6. Population freeze

Input: frozen discovery, confidence and reason results.

Method: write the candidate population, scope registry, contract identities and
SHA-256 checksums. Downstream stages read only this frozen population.

## 7. Onboarding handoff (F01.5)

Input: the frozen Population-0 freeze, candidate/source records, canonical
250 m scope and frozen discovery/network snapshots.

Method: verify the freeze and all artifact hashes, bind every candidate to the
canonical scope, resolved corridor and discovery snapshot, materialize the
canonical `BridgeCandidate.to_onboarding_input()` request and write the handoff
inventory/manifest. Stage 07 does not implement F01.5: asset resolution,
geometry construction, acquisition/track selection, preparation, geocoding,
radar-layer extraction, QA, onboarding manifests and partial reports remain
owned by canonical F01.5 and are invoked only through its public interface.

## 8. Eligibility

Input: the frozen population and onboarding outcomes.

Method: apply versioned inclusion/exclusion rules to produce disjoint included
and excluded bridge sets. Eligibility is frozen before measurement support.

## 9. Measurement support

Input: an included candidate and its onboarding geometry.

Method: project the canonical footprint from EPSG:4326 into the WGS 84 / UTM
zone implied by its centroid, then rasterise it on a 2.0 m grid aligned to the
projected CRS origin. The support mask uses `ALL_TOUCHED` rasterisation; the
guard band extends 30.0 m from the footprint and the background ring extends to
200.0 m. Guard and ring use pixel-centre membership and are subtracted from the
support so the three masks are disjoint. Every candidate manifest records the
CRS, affine transform, grid size, mask contracts, pixel counts, upstream
eligibility hashes and the SHA-256 of each GeoTIFF. Masks are content-addressed
and never derived from OCV outcomes.

## 10. Analysis dataset

Input: frozen eligibility, measurement support and optional OCV/persistence
tables.

Method: verify every support manifest and mask hash against the frozen
eligibility artifacts, compute per-candidate morphology from the projected
onboarding footprint (area, perimeter, rotated-rectangle length/width/aspect,
compactness, axis azimuth) and the support pixel counts, and join by stable
candidate identity. OCV and persistence are optional inputs: when absent, their
tables are written header-only and the analysis dataset records
`NOT_AVAILABLE`; no value is fabricated. Results, tables and statistics are
derived only from this frozen dataset.

## 11. Publication export (Paper-3 Stage 10)

Input: verified frozen population, candidate/confidence/reason coverage,
eligibility, measurement-support provenance and the private analysis dataset.

Method: recompute the population canonical hash and verify every declared
artifact hash; verify candidate, confidence, reason, eligibility and analysis
coverage; project only publication-approved fields; replace private source paths
with public artifact types and content identities; export public contracts,
source attribution, field lineage and dual hash manifests; scan every output for
private information; run the self-contained public verifier; rebuild the public
analysis dataset from the published tables; and promote atomically.

The export never reruns upstream stages, changes candidate membership or
scientific values, imputes unavailable data, or claims implementation
reproducibility. C06-only data is always labelled `PILOT`; `FINAL` is reserved
for a frozen six-corridor population.

## 12. Reproducibility checks

- byte-identical repeated exports;
- identical identities/hashes under input reordering;
- snapshot relocation invariance;
- content-change identity changes;
- offline replay with network blocked;
- upstream frozen-hash comparisons before and after code changes.

## 12. Exclusions

The study does not use candidate counts, SAR availability, OCV values or
eligibility outcomes to choose a corridor or scope. It does not infer
structural condition or damage from the corridor-resolution stage.
