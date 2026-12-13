"""Independent geometry/elevation reference classification helpers.

Read-only. No SAR access, no OCV/P computation, no frozen artifact writes.
"""
from __future__ import annotations

import hashlib
import json
import math
import re


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def haversine_m(lon1, lat1, lon2, lat2) -> float:
    radius = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (math.sin(dphi / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2)
    return 2 * radius * math.asin(math.sqrt(a))


def local_xy(lon, lat, origin_lon, origin_lat):
    mean = math.radians((lat + origin_lat) / 2.0)
    return ((lon - origin_lon) * 111320.0 * math.cos(mean),
            (lat - origin_lat) * 110540.0)


def parse_wkt_multilinestring(wkt: str) -> list[list[tuple[float, float]]]:
    lines = []
    for block in re.findall(r"\(\(([^()]*)\)\)", wkt or ""):
        coords = [(float(a), float(b)) for a, b in re.findall(
            r"(-?\d+\.\d+)\s+(-?\d+\.\d+)", block)]
        if coords:
            lines.append(coords)
    return lines


def centroid_lonlat(points: list[tuple[float, float]]):
    if not points:
        return None
    return {"lon": sum(p[0] for p in points) / len(points),
            "lat": sum(p[1] for p in points) / len(points)}


def polygon_metrics(points: list[tuple[float, float]]) -> dict:
    if len(points) < 4:
        return {"area_m2": None, "perimeter_m": None, "implied_width_m": None,
                "orientation_deg": None}
    closed = points[0] == points[-1]
    ring = points if closed else points + [points[0]]
    origin = ring[0]
    xy = [local_xy(lon, lat, origin[0], origin[1]) for lon, lat in ring]
    area = 0.0
    for index in range(len(xy) - 1):
        area += xy[index][0] * xy[index + 1][1] - xy[index + 1][0] * xy[index][1]
    area = abs(area) / 2.0
    perimeter = sum(math.dist(xy[i], xy[i + 1]) for i in range(len(xy) - 1))
    # Principal axis from boundary vertices.
    xs = [p[0] for p in xy[:-1]]
    ys = [p[1] for p in xy[:-1]]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs) / len(xs)
    syy = sum((y - my) ** 2 for y in ys) / len(ys)
    sxy = sum((xs[i] - mx) * (ys[i] - my) for i in range(len(xs))) / len(xs)
    angle = 0.5 * math.atan2(2 * sxy, sxx - syy)
    return {"area_m2": area, "perimeter_m": perimeter,
            "implied_width_m": area / perimeter if perimeter else None,
            "orientation_deg": math.degrees(angle), "closed": closed}


def classify_source_independence(kind: str) -> str:
    return {
        "SURVEY": "INDEPENDENT_SURVEY",
        "MAPPING": "INDEPENDENT_MAPPING_SOURCE",
        "ASSET_GEOMETRY": "DERIVED_FROM_EXISTING_ASSET_GEOMETRY",
        "SAR": "DERIVED_FROM_SAR",
        "UNKNOWN": "UNKNOWN_DEPENDENCY",
    }.get(kind, "UNKNOWN_DEPENDENCY")


def identity_match(reference_ref: str, target_ref: str, distance_m: float,
                   reference_name: str = "", target_name: str = "") -> str:
    """Ref-based match; proximity alone never establishes identity."""
    if distance_m is None or distance_m > 100.0:
        return "NOT_ESTABLISHED"
    if reference_ref:
        return "ESTABLISHED" if reference_ref == target_ref else "NOT_ESTABLISHED"
    if reference_name and target_name and reference_name.lower() == target_name.lower():
        return "ESTABLISHED"
    return "NOT_ESTABLISHED"


def classify_footprint(has_polygon: bool, survey_verified: bool) -> str:
    if has_polygon and survey_verified:
        return "VERIFIED_DECK_FOOTPRINT"
    if has_polygon:
        return "APPROXIMATE_FOOTPRINT"
    return "CENTERLINE_ONLY"


def classify_elevation(absolute: bool, height_above_terrain: bool,
                       terrain_only: bool) -> str:
    if absolute:
        return "ABSOLUTE_DECK_ELEVATION"
    if height_above_terrain:
        return "DECK_HEIGHT_ABOVE_TERRAIN"
    if terrain_only:
        return "TERRAIN_ELEVATION_ONLY"
    return "HEIGHT_NOT_ESTABLISHED"


def vertical_compatibility(datum_a: str, datum_b: str,
                           transformation: bool) -> str:
    if not datum_a or not datum_b:
        return "NOT_COMPARABLE"
    if datum_a != datum_b and not transformation:
        return "NOT_COMPARABLE"
    return "COMPARABLE"


def height_sensitivity(incidence_deg: float, height_m: float) -> float:
    if incidence_deg <= 0 or height_m < 0:
        raise ValueError("invalid incidence or height")
    return height_m / math.tan(math.radians(incidence_deg))


def classify_attribution(identity: bool, footprint: bool, elevation: bool,
                         horizontal: bool, projection: bool,
                         uncertainty_bounded: bool) -> str:
    if not identity:
        return "ABSOLUTE_ATTRIBUTION_NOT_ESTABLISHED"
    if identity and footprint and elevation and horizontal and projection and uncertainty_bounded:
        return "ABSOLUTE_ATTRIBUTION_VALIDATED"
    if footprint or elevation or horizontal:
        return "ABSOLUTE_ATTRIBUTION_LIMITED"
    return "ABSOLUTE_ATTRIBUTION_NOT_ESTABLISHED"


def classify_evidence(independent_sources: int, verified_geometry: bool,
                      verified_elevation: bool) -> str:
    if independent_sources >= 1 and verified_geometry and verified_elevation:
        return "EVIDENCE_SUFFICIENT"
    if independent_sources >= 1 and (verified_geometry or verified_elevation):
        return "EVIDENCE_PARTIALLY_SUFFICIENT"
    return "EVIDENCE_INSUFFICIENT"


def classify_layover(height_known: bool, incidence_known: bool,
                     terrain_known: bool) -> str:
    if height_known and incidence_known and terrain_known:
        return "ASSESSABLE"
    return "NOT_ESTABLISHED"
