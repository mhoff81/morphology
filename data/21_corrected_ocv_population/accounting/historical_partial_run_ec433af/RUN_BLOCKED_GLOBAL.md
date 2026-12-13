# PAPER3 CORRECTED OCV POPULATION — GLOBAL BLOCKER

Status: `BLOCKED` (not frozen)

Validation gate: `PASS`
Validation manifest canonical SHA-256:
`40cef0682f0684db4f8ef185ef39836638fb6d75afbefa7e333215cce4bbbffa`

## Exact global blocker

The frozen, validated real-SLC materializer (`paper3tools/cmd/paper3realslc`)
resolves exactly one `(subswath, polarization)` channel per source product and
returns `SOURCE_IDENTITY_MISMATCH: mixed channel plan` for any product whose
frozen requirement fan-out spans more than one subswath.

The frozen population contains such products:

- single-channel products: `1548` (`10652` observations)
- multi-channel products: `832` (`15192` observations)
- subswath histogram: 1=`1548`, 2=`590`, 3=`242`

Reproduced evidence: source product `0080190b-7c62-4293-8737-6aaf767ce4b2` failed
with `paper3realslc failed: paper3realslc: SOURCE_IDENTITY_MISMATCH: mixed channel plan` (artifact
`work/failed/0080190b-7c62-4293-8737-6aaf767ce4b2.json`).

This is systematic (832 / 2380 products, 35%), not a single typed product
failure. Completing the frozen population requires an operational extension to
the frozen validated runner. No frozen scientific semantic was modified.

## Additional execution constraint

Measured sequential throughput (source-product concurrency = 1):

- 1-observation product: `36.8 s` for `1,450,333,237` retrieved bytes
- 52-fan-out product: `353.4 s` for `1,252,399,104` retrieved bytes

The full population implies roughly `3.0–3.3 TB` of sequential CDSE retrieval
and several tens of hours of wall-clock time. The runner checkpoints every
product, so the run is resumable, but the physical run cannot complete inside
this session.

## What was completed (real, verified)

- validation gate and frozen input hashes: `PASS`
- deterministic full-processing plan: `2380` products, `9585` requirements,
  `25887` observations, `238` assets, plan SHA-256
  `bb914f0a6088ebed33c491712ba0c45908ea81338d00f348b451bcb59605b8ab`
- 8 validated products reused with permanent artifacts
- 1 new single-channel product materialized and evicted
- 3 typed source failures persisted (2 frozen validation failures + 1
  multi-channel rejection)
- artifact-only replay: `PASS`, `0` downloads, `0` database reads/writes
- A/D/F/S/Gamma2 reproduction: `69/69`, OCV hash reproduction `204/204`,
  P reproduction `27/27`, compatible persistence series `11`
- temporary SLC bytes `0`, temporary ComplexWindow bytes `0`
- historical baseline and private R_E hashes unchanged

Partial accounting: `12/2380` products,
`69/9585` requirements,
`312/25887` observations.

Partial canonical run SHA-256:
`ec433af292d6ee3a2644aeade738fd923d7ad46cebd38f0167919d6f32366511`

## Resume

```text
python3 paper3/scripts/24_corrected_ocv_population.py --execute
python3 paper3/scripts/24_corrected_ocv_population.py --finalize
```

`--execute` resumes from immutable per-product manifests and does not redownload
completed products.
