"""Independent Sentinel-1 CInt16 SLC decoder and OCV recomputation.

This module deliberately does not import the production Go/Go-adjacent
implementations. It parses the source TIFF itself, performs SigV4 range reads,
decodes real complex samples, and recomputes the frozen peak/median mask and
A/D/F/gamma2 formulas.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path

CDSE_ENDPOINT = "https://eodata.dataspace.copernicus.eu"
TIFF_TAGS = {256: "width", 257: "height", 258: "bits", 259: "compression",
             262: "photometric", 273: "strip_offsets", 277: "samples_per_pixel",
             278: "rows_per_strip", 279: "strip_byte_counts", 284: "planar_config",
             339: "sample_format"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_env(path: Path) -> dict:
    values = {}
    if not path.is_file():
        return values
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


class CdseReader:
    def __init__(self, credentials: dict, cache_dir: Path):
        self.credentials = credentials
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.bytes_fetched = 0
        self.cache_hits = 0
        self.fetches = 0
        self.source_hashes = {}

    def get(self, url: str, start: int, length: int) -> bytes:
        key = sha256_bytes((url + "|" + str(start) + "|" + str(length)).encode())
        path = self.cache_dir / (key + ".bin")
        if path.is_file():
            self.cache_hits += 1
            return path.read_bytes()
        key_id = self.credentials.get("AWS_ACCESS_KEY_ID")
        secret = self.credentials.get("AWS_SECRET_ACCESS_KEY")
        if not key_id or not secret:
            raise RuntimeError("CDSE credentials absent")
        end = start + length - 1
        command = ["curl", "-sS", "--max-time", "180",
                   "--aws-sigv4", "aws:amz:default:s3",
                   "--user", key_id + ":" + secret,
                   "-r", f"{start}-{end}", "-o", "-", url]
        proc = subprocess.run(command, capture_output=True, timeout=240)
        if proc.returncode != 0:
            raise RuntimeError("range retrieval failed: " + proc.stderr.decode()[:300])
        data = proc.stdout
        if len(data) != length:
            raise RuntimeError(f"range length {len(data)} != {length} for {start}")
        path.write_bytes(data)
        self.bytes_fetched += len(data)
        self.fetches += 1
        self.source_hashes[key] = sha256_bytes(data)
        return data


def _values(raw: bytes, kind: int, count: int, little: bool) -> list[int]:
    order = "little" if little else "big"
    size = {3: 2, 4: 4, 16: 8}[kind]
    return [int.from_bytes(raw[i:i + size], order, signed=False)
            for i in range(0, size * count, size)]


def parse_tiff_layout(header: bytes, fetch, size_limit: int = 1 << 20) -> dict:
    if len(header) < 8:
        raise RuntimeError("short TIFF header")
    little = header[:2] == b"II"
    if header[:2] not in (b"II", b"MM"):
        raise RuntimeError("bad TIFF byte order")
    order = "little" if little else "big"
    if int.from_bytes(header[2:4], order) != 42:
        raise RuntimeError("bad TIFF magic")
    ifd_offset = int.from_bytes(header[4:8], order)
    head = fetch(ifd_offset, 2)
    count = int.from_bytes(head, order)
    if count <= 0 or count > 4096:
        raise RuntimeError("bad IFD entry count")
    ifd = fetch(ifd_offset, 2 + 12 * count + 4)
    layout = {"little": little}
    for index in range(count):
        entry = ifd[2 + index * 12:2 + (index + 1) * 12]
        tag = int.from_bytes(entry[0:2], order)
        kind = int.from_bytes(entry[2:4], order)
        n = int.from_bytes(entry[4:8], order)
        if tag not in TIFF_TAGS or kind not in (3, 4, 16):
            continue
        size = {3: 2, 4: 4, 16: 8}[kind] * n
        if size <= 4:
            raw = entry[8:8 + size]
        else:
            offset = int.from_bytes(entry[8:12], order)
            if size > size_limit:
                raise RuntimeError("TIFF tag value too large")
            raw = fetch(offset, size)
        layout[TIFF_TAGS[tag]] = _values(raw, kind, n, little)
    for required in ("width", "height", "bits", "compression", "samples_per_pixel",
                     "rows_per_strip", "strip_offsets", "strip_byte_counts",
                     "sample_format"):
        if required not in layout:
            raise RuntimeError("missing TIFF tag " + required)
    layout["width"] = int(layout["width"][0])
    layout["height"] = int(layout["height"][0])
    layout["bits"] = int(layout["bits"][0])
    layout["compression"] = int(layout["compression"][0])
    layout["samples_per_pixel"] = int(layout["samples_per_pixel"][0])
    layout["rows_per_strip"] = int(layout["rows_per_strip"][0])
    layout["sample_format"] = int(layout["sample_format"][0])
    layout["strip_offsets"] = [int(v) for v in layout["strip_offsets"]]
    layout["strip_byte_counts"] = [int(v) for v in layout["strip_byte_counts"]]
    return layout


def product_url(product_name: str, relative_path: str) -> str:
    match = re.search(r"_(\d{8})T\d{6}_", product_name)
    if not match:
        raise RuntimeError("cannot derive acquisition date from product name")
    date = match.group(1)
    return (CDSE_ENDPOINT + "/eodata/Sentinel-1/SAR/IW_SLC__1S/" +
            date[:4] + "/" + date[4:6] + "/" + date[6:8] + "/" +
            product_name + "/" + relative_path.lstrip("./"))


def decode_complex_cells(reader: CdseReader, url: str, layout: dict,
                         burst_line_start: int, window_line_start: int,
                         window_sample_start: int, cells: list[dict]) -> dict:
    width = layout["width"]
    rows_per_strip = layout["rows_per_strip"]
    offsets = layout["strip_offsets"]
    counts = layout["strip_byte_counts"]
    strip_cache = {}
    samples = []
    zero_fill = 0
    invalid = 0
    for cell in cells:
        row = burst_line_start + window_line_start + int(cell["row"])
        sample = window_sample_start + int(cell["col"])
        if row < 0 or row >= layout["height"] or sample < 0 or sample >= width:
            invalid += 1
            continue
        strip_index = row // rows_per_strip
        local_row = row % rows_per_strip
        if strip_index >= len(offsets):
            invalid += 1
            continue
        if strip_index not in strip_cache:
            strip_cache[strip_index] = reader.get(
                url, offsets[strip_index], counts[strip_index])
        strip = strip_cache[strip_index]
        offset = (local_row * width + sample) * 4
        if offset + 4 > len(strip):
            invalid += 1
            continue
        i = int.from_bytes(strip[offset:offset + 2], "little", signed=True)
        q = int.from_bytes(strip[offset + 2:offset + 4], "little", signed=True)
        if i == 0 and q == 0:
            zero_fill += 1
        samples.append({"row": int(cell["row"]), "col": int(cell["col"]),
                        "i": i, "q": q, "power": i * i + q * q})
    checksum = sha256_bytes(json.dumps(samples, sort_keys=True).encode())
    strip_checksum = sha256_bytes(b"".join(
        strip_cache[key] for key in sorted(strip_cache))) if strip_cache else None
    return {"samples": samples, "invalid_sample_count": invalid,
            "zero_fill_count": zero_fill, "sample_count": len(samples),
            "extracted_artifact_sha256": checksum,
            "source_strip_sha256": strip_checksum,
            "strips_fetched": len(strip_cache),
            "strip_byte_count": sum(len(v) for v in strip_cache.values())}


def _components(cells: list[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    remaining = set(cells)
    result = []
    while remaining:
        start = remaining.pop()
        stack = [start]
        component = [start]
        while stack:
            row, col = stack.pop()
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if dr == 0 and dc == 0:
                        continue
                    neighbour = (row + dr, col + dc)
                    if neighbour in remaining:
                        remaining.remove(neighbour)
                        stack.append(neighbour)
                        component.append(neighbour)
        result.append(component)
    return result


def recompute_mask_ocv(samples: list[dict]) -> dict:
    if not samples:
        return {"mask_status": "NO_QUALIFIED_ECHO", "cells": [], "A": None,
                "D": None, "F": None, "gamma2": None, "gamma2_floor": None,
                "peak_power": None, "median_power": None, "threshold_power": None}
    values = sorted(sample["power"] for sample in samples)
    peak_sample = max(samples, key=lambda s: (s["power"], -s["row"], -s["col"]))
    peak = peak_sample["power"]
    n = len(values)
    median = values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2.0
    threshold = max(0.30 * peak, 5.0 * median)
    candidates = [(s["row"], s["col"]) for s in samples if s["power"] >= threshold]
    components = _components(candidates)
    retained = [cell for component in components if len(component) >= 2
                for cell in component]
    retained.sort()
    if peak <= 0 or len(retained) < 2:
        return {"mask_status": "NO_QUALIFIED_ECHO", "cells": [],
                "A": None, "D": None, "F": None, "gamma2": None,
                "gamma2_floor": None, "peak_power": peak, "median_power": median,
                "threshold_power": threshold}
    rows = [cell[0] for cell in retained]
    cols = [cell[1] for cell in retained]
    a = len(retained)
    bbox = (max(rows) - min(rows) + 1) * (max(cols) - min(cols) + 1)
    by_cell = {(s["row"], s["col"]): s for s in samples}
    sum_re = sum(by_cell[cell]["i"] for cell in retained)
    sum_im = sum(by_cell[cell]["q"] for cell in retained)
    sum_abs2 = sum(by_cell[cell]["power"] for cell in retained)
    denominator = a * sum_abs2
    gamma2 = (sum_re * sum_re + sum_im * sum_im) / denominator if denominator > 0 else None
    floor = (a * gamma2 - 1) / (a - 1) if gamma2 is not None and a >= 2 else None
    return {
        "mask_status": "AVAILABLE",
        "cells": [{"row": r, "col": c} for r, c in retained],
        "A": a,
        "D": a / bbox,
        "F": len([component for component in components if len(component) >= 2]),
        "gamma2": gamma2,
        "gamma2_floor": floor,
        "peak_power": peak,
        "peak_cell": {"row": peak_sample["row"], "col": peak_sample["col"]},
        "median_power": median,
        "threshold_power": threshold,
    }
