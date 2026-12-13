#!/usr/bin/env python3
"""Persist complete native-window intensity evidence for bounded real SLC.

Targets: two validated end-to-end acquisitions and one large-window acquisition
from the product-pinned max-product stage.  For each target the complete native
OCV analysis window is fetched with one verified S3 range, decoded to exact
CInt16 |z|^2, persisted as S_REFERENCE_EVIDENCE_V1, independently decoded,
looked up with a controlled reference rectangle, checkpointed, rebuilt for
determinism, and the temporary raw window is evicted.  No S is computed.
"""
from __future__ import annotations

import hashlib
import json
import os
import resource
import shutil
import struct
import sys
import time
import zlib
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True

STAGE = Path(__file__).resolve().parent.parent
RESEARCH = STAGE.parents[1]
ANALYSIS = STAGE.parent
MVP = Path("/home/projects/erlking_mvp")
E2E_PRIVATE = Path("/home/projects/railway_ocv_end_to_end_private_v1")
PINNED = ANALYSIS / "railway_slc_product_pinned_source_resolution_v1"
PRIVATE = Path("/home/projects/railway_s_reference_evidence_v1_private")
TEMP = Path("/home/projects/railway_ocv_corrected_temp_v1/s_evidence")
E2E_CODE = ANALYSIS / "railway_ocv_end_to_end_slc_validation_v1" / "code"
POP = RESEARCH / "data" / "21_corrected_ocv_population"

sys.path.insert(0, str(STAGE / "code"))
sys.path.insert(0, str(E2E_CODE))
import evidence_format as fmt  # noqa: E402
import independent_evidence_decoder as ind  # noqa: E402
import independent_decoder as src  # noqa: E402


def read_json(path):
    return json.loads(Path(path).read_text())


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    staged.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(staged, path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def directory_bytes(root: Path) -> int:
    total = 0
    if not Path(root).exists():
        return 0
    for path in Path(root).rglob("*"):
        try:
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_size
        except FileNotFoundError:
            continue
    return total


def load_e2e_products() -> dict:
    inv = read_json(ANALYSIS / "railway_ocv_end_to_end_slc_validation_v1" /
                    "source_inventory.json")
    return {p["source_product_id"]: p for p in inv["products"]}


def load_manifest_sha(root: Path) -> str:
    results = read_json(root / "results" / "materialization_results.json")
    for entry in (results.get("source") or {}).get("files") or []:
        if entry.get("role") == "MANIFEST":
            return entry["sha256"]
    raise RuntimeError("manifest sha missing")


def find_by_key(directory: Path, asset_id: str, acquisition_id: str) -> dict:
    for path in sorted(directory.glob("*.json")):
        item = read_json(path)
        if (item.get("AssetID") == asset_id
                and item.get("AcquisitionID") == acquisition_id):
            return item
    raise RuntimeError(f"artifact missing for {asset_id} {acquisition_id}")


def find_geolocation_sha(root: Path, acquisition_id: str,
                         observation_geometry_id: str) -> str:
    for path in sorted((root / "provenance" / "geolocation").glob("*.json")):
        item = read_json(path)
        if (item.get("acquisition_id") == acquisition_id
                and item.get("observation_geometry_id") == observation_geometry_id):
            return path.stem
    raise RuntimeError("geolocation identity missing")


def build_target(root: Path, product: dict, acquisition_id: str,
                 asset_id: str | None = None) -> dict:
    specs = []
    for path in sorted((root / "provenance" / "window_specifications").glob("*.json")):
        item = read_json(path)
        if item.get("acquisition_id") == acquisition_id and (
                asset_id is None or item.get("asset_id") == asset_id):
            specs.append(item)
    if not specs:
        raise RuntimeError("window spec missing")
    spec = specs[0]
    asset_id = spec["asset_id"]
    obs = find_by_key(root / "observations", asset_id, acquisition_id)
    mask = find_by_key(root / "masks", asset_id, acquisition_id)
    support = None
    support_sha = (mask.get("Support") or {}).get("SHA256")
    if support_sha and (root / "supports" / f"{support_sha}.json").is_file():
        support = read_json(root / "supports" / f"{support_sha}.json")
    if support is None:
        for path in sorted((root / "supports").glob("*.json")):
            candidate = read_json(path)
            if (candidate.get("asset_id") == asset_id
                    and candidate.get("observation_geometry_id")
                    == spec.get("observation_geometry_id")
                    and candidate.get("window_line_origin")
                    == spec.get("line_start")):
                support = candidate
                break
    if support is None:
        raise RuntimeError("measurement support missing")
    geo_sha = find_geolocation_sha(root, acquisition_id,
                                   spec["observation_geometry_id"])
    return {
        "root": root,
        "product": product,
        "spec": spec,
        "observation": obs,
        "mask": mask,
        "support": support,
        "geolocation_sha256": geo_sha,
        "asset_id": asset_id,
        "acquisition_id": acquisition_id,
    }


def fetch_window(target: dict, reader: src.CdseReader) -> dict:
    product = target["product"]
    spec = target["spec"]
    url = src.product_url(product["product_name"], product["measurement_path"])
    header = reader.get(url, 0, 1 << 20)
    layout = src.parse_tiff_layout(
        header, lambda offset, length: reader.get(url, offset, length),
        size_limit=8 << 20)
    width = layout["width"]
    offsets = layout["strip_offsets"]
    counts = layout["strip_byte_counts"]
    line_start = int(spec["line_start"])
    rows = int(spec["line_count"])
    sample_start = int(spec["sample_start"])
    sample_count = int(spec["sample_count"])
    if line_start < 0 or line_start + rows > layout["height"]:
        raise RuntimeError("EVIDENCE_DOMAIN_INCOMPLETE: lines outside raster")
    if sample_start < 0 or sample_start + sample_count > width:
        raise RuntimeError("EVIDENCE_DOMAIN_INCOMPLETE: samples outside raster")
    if layout["rows_per_strip"] != 1:
        raise RuntimeError("EVIDENCE_DOMAIN_INCOMPLETE: non-unit rows_per_strip")
    contiguous = all(offsets[i + 1] - offsets[i] == counts[i]
                     for i in range(line_start, line_start + rows - 1))
    if not contiguous:
        raise RuntimeError("EVIDENCE_DOMAIN_INCOMPLETE: non-contiguous strips")
    start = offsets[line_start]
    end = offsets[line_start + rows - 1] + counts[line_start + rows - 1]
    length = end - start
    expected = rows * width * 4
    if length != expected:
        raise RuntimeError("EVIDENCE_DOMAIN_INCOMPLETE: window length mismatch")
    raw = reader.get(url, start, length)
    key = hashlib.sha256((url + "|" + str(start) + "|" + str(length)).encode()).hexdigest()
    cache_path = reader.cache_dir / (key + ".bin")
    decoded = fmt.intensity_from_complex(raw, width, rows)
    intensity = decoded["intensity"][:, sample_start:sample_start + sample_count]
    validity = decoded["validity"][:, sample_start:sample_start + sample_count]
    return {
        "url": url,
        "layout": layout,
        "line_start": line_start,
        "sample_start": sample_start,
        "rows": rows,
        "sample_count": sample_count,
        "raw_bytes": len(raw),
        "raw_cache_path": str(cache_path),
        "intensity": intensity,
        "validity": validity,
        "zero_fill_count": decoded["zero_fill_count"],
        "max_intensity": decoded["max_intensity"],
        "min_intensity": decoded["min_intensity"],
    }


def build_identity(target: dict, fetch: dict) -> dict:
    product = target["product"]
    spec = target["spec"]
    support = target["support"]
    mask = target["mask"]
    obs = target["observation"]
    support_cells = support.get("support_cells") or []
    support_cells_sha = hashlib.sha256(
        json.dumps(support_cells, sort_keys=True,
                   separators=(",", ":")).encode()).hexdigest()
    domain = {
        "source_product_id": product["source_product_id"],
        "measurement_component_id": product["measurement_sha256"],
        "native_window_origin": [fetch["line_start"], fetch["sample_start"]],
        "native_window_dimensions": [fetch["rows"], fetch["sample_count"]],
        "annotation_sha256": support["annotation_sha256"],
        "measurement_support_id": support["support_id"],
    }
    domain_sha = hashlib.sha256(
        json.dumps(domain, sort_keys=True,
                   separators=(",", ":")).encode()).hexdigest()
    provenance = obs.get("Provenance") or {}
    pattern = provenance.get("Pattern") or {}
    channel = (f"{pattern.get('OrbitDirection')}:"
               f"{pattern.get('RelativeOrbit')}:{spec.get('subswath')}:"
               f"{spec.get('polarization')}")
    return {
        "asset_id": target["asset_id"],
        "asset_geometry_sha256": support["geometry_sha256"],
        "acquisition_id": target["acquisition_id"],
        "source_product_id": product["source_product_id"],
        "source_product_manifest_sha256": product["manifest_sha256"],
        "measurement_component_id": product["measurement_sha256"],
        "annotation_sha256": support["annotation_sha256"],
        "annotation_geometry_sha256": target["geolocation_sha256"],
        "channel_id": channel,
        "polarization": spec["polarization"],
        "subswath": spec["subswath"],
        "burst_identity": str(spec["catalogue_burst_id"]),
        "native_window_origin": [fetch["line_start"], fetch["sample_start"]],
        "native_window_dimensions": [fetch["rows"], fetch["sample_count"]],
        "measurement_support_id": support["support_id"],
        "support_cells_sha256": support_cells_sha,
        "qualified_mask_identity": mask.get("MaskSHA256") or mask.get("CanonicalSHA256"),
        "intensity_domain_identity": "domain:" + domain_sha[:40],
        "intensity_encoding": "|z|^2=I^2+Q^2;uint32_le;exact",
        "scientific_contract_version": "OCV_S_REFERENCE_EVIDENCE_V1",
        "evidence_contract_version": "S_REFERENCE_EVIDENCE_V1",
    }


def process_target(name: str, target: dict, reader: src.CdseReader) -> dict:
    started = time.time()
    fetch = fetch_window(target, reader)
    raw = Path(fetch["raw_cache_path"]).read_bytes()
    peak_temp_bytes = directory_bytes(TEMP)
    identity = build_identity(target, fetch)
    metadata = fmt.build_metadata(
        identity, zero_fill_count=fetch["zero_fill_count"],
        max_intensity=fetch["max_intensity"])
    out_path = PRIVATE / "artifacts" / f"{metadata['evidence_id'].replace(':', '_')}.srefv1"
    t0 = time.time()
    written = fmt.write_artifact(out_path, metadata, fetch["intensity"],
                                 fetch["validity"])
    write_seconds = time.time() - t0
    # Deterministic rebuild from the same immutable bytes.
    artifact2, info2 = fmt.build_artifact(metadata, fetch["intensity"],
                                          fetch["validity"])
    deterministic = info2["file_sha256"] == written["file_sha256"]
    # Independent decode (separate module/serialization path).
    t0 = time.time()
    decoded = ind.decode(out_path)
    read_seconds = time.time() - t0
    # Independent intensity recomputation directly from raw CInt16.
    samples = np.frombuffer(raw, dtype="<i2").reshape(fetch["rows"],
                                                      fetch["layout"]["width"], 2)
    i = samples[:, :, 0].astype(np.int64)
    q = samples[:, :, 1].astype(np.int64)
    expected_power = (i * i + q * q)[:, fetch["sample_start"]:
                                     fetch["sample_start"] + fetch["sample_count"]]
    numerical_equal = bool(np.array_equal(
        decoded["intensity"].astype(np.int64), expected_power))
    # Controlled 3x9 reference rectangle near the centre (mathematical fixture,
    # not a railway S geometry and not an S calculation).
    r0 = max(0, decoded["height"] // 2 - 1)
    c0 = max(0, decoded["width"] // 2 - 4)
    reference = {
        "line_start": decoded["origin_line"] + r0,
        "line_end": decoded["origin_line"] + r0 + 3,
        "bin_start": decoded["origin_bin"] + c0,
        "bin_end": decoded["origin_bin"] + c0 + 9,
        "expected_identity": {
            "source_product_id": identity["source_product_id"],
            "acquisition_id": identity["acquisition_id"],
            "annotation_sha256": identity["annotation_sha256"],
            "measurement_support_id": identity["measurement_support_id"],
        },
    }
    looked = ind.lookup(decoded, reference)
    lookup_equal = bool(np.array_equal(
        np.asarray(looked["intensity"], dtype=np.int64),
        expected_power[r0:r0 + 3, c0:c0 + 9]))
    # Outside-domain and wrong-acquisition fail-closed probes.
    outside = None
    try:
        ind.lookup(decoded, {
            "line_start": decoded["origin_line"] + decoded["height"] - 1,
            "line_end": decoded["origin_line"] + decoded["height"] + 1,
            "bin_start": decoded["origin_bin"],
            "bin_end": decoded["origin_bin"] + 2,
        })
        outside = "NO_FAILURE"
    except ind.LookupError as exc:
        outside = exc.code
    wrong = None
    try:
        ind.lookup(decoded, {
            "line_start": reference["line_start"],
            "line_end": reference["line_end"],
            "bin_start": reference["bin_start"],
            "bin_end": reference["bin_end"],
            "expected_identity": {"acquisition_id": "acq:wrong"},
        })
        wrong = "NO_FAILURE"
    except ind.LookupError as exc:
        wrong = exc.code
    suff = ind.sufficiency(decoded)
    # Checkpoint.
    checkpoint = {
        "schema": "railway-s-reference-evidence/checkpoint/1",
        "job_identity": {
            "asset_id": identity["asset_id"],
            "acquisition_id": identity["acquisition_id"],
            "source_product_id": identity["source_product_id"],
            "measurement_support_id": identity["measurement_support_id"],
        },
        "annotation_sha256": identity["annotation_sha256"],
        "evidence_id": metadata["evidence_id"],
        "evidence_artifact_sha256": written["file_sha256"],
        "evidence_contract_version": "S_REFERENCE_EVIDENCE_V1",
        "completion_status": "EVIDENCE_PERSISTED",
    }
    checkpoint_path = PRIVATE / "checkpoints" / f"{metadata['evidence_id'].replace(':', '_')}.json"
    write_json(checkpoint_path, checkpoint)
    checkpoint_verified = (read_json(checkpoint_path)["evidence_artifact_sha256"]
                           == sha256_file(out_path))
    # Evict the temporary raw window after evidence is durable and verified.
    evicted = False
    raw_path = Path(fetch["raw_cache_path"])
    if written["file_sha256"] and numerical_equal and checkpoint_verified:
        raw_path.unlink(missing_ok=True)
        evicted = not raw_path.exists()
    # Reference lookup still works after eviction (reads evidence only).
    post_evict = ind.lookup(ind.decode(out_path), reference)
    artifact_bytes = out_path.stat().st_size
    compressed = len(zlib.compress(artifact2, 9))
    return {
        "name": name,
        "evidence_id": metadata["evidence_id"],
        "evidence_path": str(out_path),
        "identity": identity,
        "metadata": metadata,
        "artifact": written,
        "checkpoint": {"path": str(checkpoint_path),
                       "verified": checkpoint_verified},
        "deterministic_rebuild": deterministic,
        "independent_decode": {
            "file_sha256": decoded["file_sha256"],
            "payload_sha256": decoded["payload_sha256"],
            "matches_written": decoded["file_sha256"] == written["file_sha256"],
            "intensity_equal_to_raw_recompute": numerical_equal,
        },
        "lookup": {
            "reference": {k: reference[k] for k in
                          ("line_start", "line_end", "bin_start", "bin_end")},
            "values_equal": lookup_equal,
            "post_eviction_ok": post_evict["evidence_id"] == metadata["evidence_id"],
            "outside_domain": outside,
            "wrong_acquisition": wrong,
        },
        "sufficiency": suff,
        "storage": {
            "artifact_bytes": artifact_bytes,
            "metadata_bytes": written["metadata_bytes"],
            "intensity_bytes": written["intensity_bytes"],
            "validity_bytes": written["validity_bytes"],
            "zlib_bytes": compressed,
            "compression_ratio": round(compressed / artifact_bytes, 6),
            "per_pixel_bytes": round(artifact_bytes / (fetch["rows"] *
                                                       fetch["sample_count"]), 6),
        },
        "window": {
            "origin_line": fetch["line_start"],
            "origin_bin": fetch["sample_start"],
            "rows": fetch["rows"],
            "cols": fetch["sample_count"],
            "raw_bytes": fetch["raw_bytes"],
            "zero_fill_count": fetch["zero_fill_count"],
            "max_intensity": fetch["max_intensity"],
        },
        "timing": {"write_seconds": round(write_seconds, 4),
                   "read_seconds": round(read_seconds, 4),
                   "total_seconds": round(time.time() - started, 3)},
        "raw_evicted": evicted,
        "raw_cache_path": fetch["raw_cache_path"],
        "peak_temp_bytes": peak_temp_bytes,
    }


def main() -> int:
    for directory in (PRIVATE / "artifacts", PRIVATE / "checkpoints",
                      PRIVATE / "manifests", TEMP / "cache"):
        directory.mkdir(parents=True, exist_ok=True)
    e2e = load_e2e_products()
    targets = []
    # Two validated end-to-end products.
    for product_id, root_name, acquisition_id, asset_id in (
            ("4e7dffed-c7c6-49f1-86ec-75822983b1d6",
             "materialized_4e7dffed", "acq:242f1e3bc17c055bfb4b408d",
             "study-bridge:0622ea225424b863bd11261a"),
            ("11148a9c-3702-47cb-a278-d7ab26f91477",
             "materialized_11148a9c", "acq:b6eda26ea114c393c63a2148",
             "study-bridge:0622ea225424b863bd11261a")):
        product = dict(e2e[product_id])
        product.setdefault("product_name", product.get("source_product_name"))
        root = E2E_PRIVATE / root_name
        product["manifest_sha256"] = load_manifest_sha(root)
        targets.append((f"e2e:{product_id[:8]}",
                        build_target(root, product, acquisition_id, asset_id)))
    # One large-window acquisition from the product-pinned max-product stage.
    pinned_root = PINNED / "results" / "durable"
    results = read_json(pinned_root / "results" / "materialization_results.json")
    source = results.get("source") or {}
    manifest_sha = next(f["sha256"] for f in source["files"]
                        if f["role"] == "MANIFEST")
    measurement = next(f for f in source["files"] if f["role"] == "MEASUREMENT")
    annotation = next(f for f in source["files"] if f["role"] == "ANNOTATION")
    product = {
        "source_product_id": source["source_product_id"],
        "product_name": source["source_product_name"],
        "measurement_path": measurement["path"],
        "measurement_sha256": measurement["sha256"],
        "annotation_sha256": annotation["sha256"],
        "manifest_sha256": manifest_sha,
    }
    targets.append(("max_product",
                    build_target(pinned_root, product,
                                 "acq:fc8ce2112220ea7ffc39046b")))

    free_before = shutil.disk_usage("/home/projects").free
    credentials = src.load_env(MVP / ".env")
    reader = src.CdseReader(credentials, TEMP / "cache")
    results_out = []
    peak_temp = 0
    peak_rss = 0
    for name, target in targets:
        record = process_target(name, target, reader)
        results_out.append(record)
        peak_temp = max(peak_temp, record.get("peak_temp_bytes", 0))
        peak_rss = max(peak_rss, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        print(json.dumps({"target": name, "evidence": record["evidence_id"],
                          "artifact_mb": round(record["storage"]["artifact_bytes"] / 1e6, 1),
                          "deterministic": record["deterministic_rebuild"],
                          "numerical": record["independent_decode"]["intensity_equal_to_raw_recompute"],
                          "lookup": record["lookup"]["values_equal"],
                          "raw_evicted": record["raw_evicted"]}, sort_keys=True))
    run = {
        "schema": "railway-s-reference-evidence/run/1",
        "contract": "S_REFERENCE_EVIDENCE_V1",
        "targets": results_out,
        "measured": {
            "peak_temporary_bytes": peak_temp,
            "peak_rss_kb": peak_rss,
            "source_bytes_fetched": reader.bytes_fetched,
            "cache_hits": reader.cache_hits,
            "fetches": reader.fetches,
            "raw_windows_evicted": all(t["raw_evicted"] for t in results_out),
            "free_bytes_before": free_before,
            "free_bytes_after": shutil.disk_usage("/home/projects").free,
        },
        "s_computed": False,
        "railway_s_geometry_defined": False,
    }
    write_json(STAGE / "results" / "evidence_run.json", run)
    print(json.dumps(run["measured"], indent=2, sort_keys=True))
    return 0 if all(t["deterministic_rebuild"]
                    and t["independent_decode"]["intensity_equal_to_raw_recompute"]
                    and t["lookup"]["values_equal"]
                    and t["raw_evicted"] for t in results_out) else 1


if __name__ == "__main__":
    raise SystemExit(main())
