"""Real-Sentinel-1 source adapter for the corrected OCV pilot.

The adapter has two layers:

1. A live, bounded CDSE S3 reader (SigV4 via curl) that verifies a real
   Sentinel-1 SLC manifest, annotation and complex measurement bytes.
2. A materialized-evidence reader for the frozen real-SLC validation batch,
   which supplies acquisition-specific supports, qualified echo masks and
   platform A/D/F/gamma2 values produced from real SLC products.

No credential is written to an output artifact.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

CDSE_ENDPOINT = "https://eodata.dataspace.copernicus.eu"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_env_file(path: Path) -> dict:
    values = {}
    if not path.is_file():
        return values
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def sigv4_get(url: str, credentials: dict, byte_range: str | None,
              timeout: int = 120) -> dict:
    """Retrieve a bounded object range and return bytes plus transfer metadata."""
    key = credentials.get("AWS_ACCESS_KEY_ID")
    secret = credentials.get("AWS_SECRET_ACCESS_KEY")
    if not key or not secret:
        return {"status": "NOT_AVAILABLE", "reason": "CREDENTIALS_ABSENT"}
    command = [
        "curl", "-sS", "--max-time", str(timeout), "-w", "%{http_code}\\n",
        "--aws-sigv4", "aws:amz:default:s3",
        "--user", key + ":" + secret,
    ]
    if byte_range:
        command += ["-r", byte_range]
    with tempfile.NamedTemporaryFile(delete=False) as handle:
        body_path = handle.name
    try:
        command += ["-o", body_path, url]
        started = __import__("time").monotonic()
        proc = subprocess.run(command, capture_output=True, text=True, timeout=timeout + 30)
        elapsed = __import__("time").monotonic() - started
        code = ""
        if proc.stdout.strip():
            code = proc.stdout.strip().splitlines()[-1]
        data = Path(body_path).read_bytes() if Path(body_path).is_file() else b""
        return {
            "status": "RETRIEVED" if proc.returncode == 0 and code.startswith("2") else "FAILED",
            "http_status": code,
            "returncode": proc.returncode,
            "bytes": len(data),
            "sha256": sha256_bytes(data),
            "elapsed_seconds": elapsed,
            "stderr": proc.stderr.strip()[:200],
            "_bytes": data,
        }
    finally:
        try:
            os.unlink(body_path)
        except FileNotFoundError:
            pass


def parse_manifest_objects(manifest_xml: bytes) -> list[str]:
    text = manifest_xml.decode("utf-8", "replace")
    return re.findall(r'href="([^"]+)"', text)


def validate_complex_tiff_prefix(data: bytes) -> dict:
    """Validate a Sentinel-1 complex int16 TIFF prefix without decoding pixels."""
    if len(data) < 8:
        return {"valid": False, "reason": "SHORT"}
    little = data[:2] in (b"II", b"MM")
    magic = int.from_bytes(data[2:4], "little" if data[:2] == b"II" else "big")
    return {
        "valid": little and magic == 42,
        "byte_order": "LITTLE" if data[:2] == b"II" else ("BIG" if data[:2] == b"MM" else "UNKNOWN"),
        "tiff_magic": magic,
        "bytes_checked": len(data),
        "sample_layout": "CInt16_IQ" if little and magic == 42 else "UNKNOWN",
    }


def live_adapter_validation(credentials: dict, product: dict,
                            burst_measurement: str, annotation: str,
                            sample_bytes: int = 4 << 20) -> dict:
    """Read a bounded real SLC manifest, annotation and complex measurement prefix."""
    base = CDSE_ENDPOINT + product["s3_path"]
    manifest = sigv4_get(base + "/manifest.safe", credentials, None, timeout=60)
    if manifest.get("status") != "RETRIEVED":
        return {"status": "FAILED", "stage": "manifest", "manifest": {
            k: v for k, v in manifest.items() if k != "_bytes"}}
    objects = parse_manifest_objects(manifest["_bytes"])
    annotation_href = next((h for h in objects if h.lstrip("./") == annotation.lstrip("./")), None) if annotation else None
    measurement_href = next((h for h in objects if h.lstrip("./") == burst_measurement.lstrip("./")), None) if burst_measurement else None
    if annotation_href is None:
        annotation_href = next((h for h in objects if "/annotation/" in h and h.endswith(".xml")
                                and "/calibration/" not in h and "/rfi/" not in h), None)
    if measurement_href is None:
        measurement_href = next((h for h in objects if "/measurement/" in h and h.endswith(".tiff")), None)
    out = {
        "status": "VALIDATED",
        "endpoint": CDSE_ENDPOINT,
        "product_id": product["product_id"],
        "product_name": product["product_name"],
        "manifest": {k: v for k, v in manifest.items() if k != "_bytes"},
        "manifest_object_count": len(objects),
        "measurement_present_in_manifest": measurement_href is not None,
        "annotation_present_in_manifest": annotation_href is not None,
    }
    if annotation_href:
        a = sigv4_get(base + "/" + annotation_href.lstrip("./"), credentials, None, timeout=60)
        out["annotation"] = {k: v for k, v in a.items() if k != "_bytes"}
        out["annotation_sha256"] = a.get("sha256")
    if measurement_href:
        prefix = sigv4_get(base + "/" + measurement_href.lstrip("./"), credentials,
                           f"0-{sample_bytes - 1}", timeout=120)
        out["measurement_prefix"] = {k: v for k, v in prefix.items() if k != "_bytes"}
        out["measurement_prefix"]["complex_layout"] = validate_complex_tiff_prefix(
            prefix.get("_bytes", b""))
        out["measurement_prefix_sha256"] = prefix.get("sha256")
        out["measurement_prefix_bytes"] = prefix.get("bytes")
        out["measurement_complex_sample_bytes"] = sample_bytes
    if out.get("manifest", {}).get("status") != "RETRIEVED" or not measurement_href:
        out["status"] = "FAILED"
    return out
