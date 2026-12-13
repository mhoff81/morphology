"""Read-only physical support reconstruction and geometry comparison.

This module uses frozen support cells, acquisition window metadata and the
acquisition's own geolocation grid. It never decodes SAR, recomputes OCV/P,
resamples masks or modifies frozen geometry.
"""
from __future__ import annotations

import hashlib
import json
import math


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    radius = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (math.sin(dphi / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2)
    return 2 * radius * math.asin(math.sqrt(a))


def _bracket(values: list[int], value: float):
    if value <= values[0]:
        return values[0], values[0], 0.0
    if value >= values[-1]:
        return values[-1], values[-1], 0.0
    for index in range(len(values) - 1):
        if values[index] <= value <= values[index + 1]:
            span = values[index + 1] - values[index]
            return values[index], values[index + 1], (value - values[index]) / span if span else 0.0
    return values[-1], values[-1], 0.0


def interpolate_geolocation(geolocation: dict, line: float, pixel: float):
    points = geolocation.get("grid_points") or []
    if not points:
        return None
    lines = sorted({int(point["line"]) for point in points})
    pixels = sorted({int(point["pixel"]) for point in points})
    by_key = {(int(point["line"]), int(point["pixel"])): point for point in points}
    l0, l1, wt = _bracket(lines, line)
    p0, p1, wp = _bracket(pixels, pixel)
    total_lat = total_lon = total_weight = 0.0
    for ll, wl in ((l0, 1.0 - wt), (l1, wt)):
        for pp, wpp in ((p0, 1.0 - wp), (p1, wp)):
            point = by_key.get((ll, pp))
            if point is None:
                continue
            weight = wl * wpp
            total_lat += weight * point["latitude"]
            total_lon += weight * point["longitude"]
            total_weight += weight
    if total_weight == 0:
        nearest = min(points, key=lambda point: (point["line"] - line) ** 2
                      + (point["pixel"] - pixel) ** 2)
        return {"lon": nearest["longitude"], "lat": nearest["latitude"],
                "height_m": None, "incidence_deg": nearest.get("incidence_deg"),
                "method": "NEAREST_GRID_POINT"}
    return {"lon": total_lon / total_weight, "lat": total_lat / total_weight,
            "height_m": None, "incidence_deg": None,
            "method": "BILINEAR_GRID_INVERSE"}


def local_metric_displacement(lon1, lat1, lon2, lat2):
    mean_lat = math.radians((lat1 + lat2) / 2.0)
    east = (lon2 - lon1) * 111320.0 * math.cos(mean_lat)
    north = (lat2 - lat1) * 110540.0
    return east, north


def local_range_azimuth_vectors(geolocation, line: float, pixel: float):
    """Return local ENU unit vectors for increasing native pixel and line."""
    points = geolocation.get("grid_points") or []
    if not points:
        return None, None
    lines = sorted({int(p["line"]) for p in points})
    pixels = sorted({int(p["pixel"]) for p in points})
    by_key = {(int(p["line"]), int(p["pixel"])): p for p in points}
    def nearest_pair(values, value):
        if len(values) == 1:
            return value, value
        for index in range(len(values) - 1):
            if values[index] <= value <= values[index + 1]:
                return values[index], values[index + 1]
        return values[-1], values[-1]
    l0, l1 = nearest_pair(lines, line)
    p0, p1 = nearest_pair(pixels, pixel)
    if l0 == l1 or p0 == p1:
        return None, None
    origin = by_key.get((l0, p0))
    range_point = by_key.get((l0, p1))
    azimuth_point = by_key.get((l1, p0))
    if not origin or not range_point or not azimuth_point:
        return None, None
    re, rn = local_metric_displacement(origin["longitude"], origin["latitude"],
                                       range_point["longitude"], range_point["latitude"])
    ae, an = local_metric_displacement(origin["longitude"], origin["latitude"],
                                       azimuth_point["longitude"], azimuth_point["latitude"])
    rnorm, anorm = math.hypot(re, rn), math.hypot(ae, an)
    if rnorm == 0 or anorm == 0:
        return None, None
    return (re / rnorm, rn / rnorm), (ae / anorm, an / anorm)


def support_points(support: dict, window: dict, geolocation: dict) -> list[dict]:
    points = []
    for cell in support.get("support_cells") or []:
        line = window["line_start"] + int(cell["row"])
        pixel = window["sample_start"] + int(cell["col"])
        mapped = interpolate_geolocation(geolocation, line, pixel)
        if mapped is None:
            continue
        points.append({"row": int(cell["row"]), "col": int(cell["col"]),
                       "line": line, "pixel": pixel,
                       "lon": mapped["lon"], "lat": mapped["lat"],
                       "method": mapped["method"]})
    return points


def centroid(points: list[dict]):
    if not points:
        return None
    return {"lon": sum(p["lon"] for p in points) / len(points),
            "lat": sum(p["lat"] for p in points) / len(points)}


def nearest_overlap(points_a: list[dict], points_b: list[dict], tolerance_m: float):
    if not points_a or not points_b:
        return {"fraction_a": 0.0, "fraction_b": 0.0, "mean": 0.0, "min": 0.0}
    def fraction(source, target):
        count = 0
        for point in source:
            distance = min(haversine_m(point["lon"], point["lat"],
                                       other["lon"], other["lat"]) for other in target)
            if distance <= tolerance_m:
                count += 1
        return count / len(source)
    fa = fraction(points_a, points_b)
    fb = fraction(points_b, points_a)
    return {"fraction_a": fa, "fraction_b": fb,
            "mean": (fa + fb) / 2.0, "min": min(fa, fb)}


def classification_intended(same_asset: bool, same_geometry: bool,
                            same_rule: bool) -> str:
    if same_asset and same_geometry and same_rule:
        return "INTENDED_TARGET_IDENTICAL"
    if same_asset and not same_geometry:
        return "INTENDED_TARGET_DIFFERENT"
    return "INTENDED_TARGET_UNRESOLVED"


def classification_native(registration_a: str, registration_b: str,
                          grid_a, grid_b) -> str:
    if not registration_a or not registration_b or tuple(grid_a) != tuple(grid_b):
        return "NOT_COMPARABLE"
    if registration_a != registration_b:
        return "CORRESPONDENCE_UNCERTAIN"
    return "GEOMETRICALLY_COMPARABLE"


def height_range_shift_m(incidence_deg: float, height_m: float) -> float:
    if incidence_deg <= 0 or height_m < 0:
        raise ValueError("invalid incidence or height")
    return height_m / math.tan(math.radians(incidence_deg))


def classify_group(pair_statuses: list[str], height_status: str,
                   independent_status: str) -> str:
    if any(status == "NOT_COMPARABLE" for status in pair_statuses):
        return "LONGITUDINAL_SUPPORT_INVALID"
    if not pair_statuses or any(status == "NOT_ESTABLISHED" for status in pair_statuses):
        return "LONGITUDINAL_SUPPORT_NOT_ESTABLISHED"
    if height_status == "NOT_ESTABLISHED" or independent_status != "VALIDATED":
        return "LONGITUDINAL_SUPPORT_LIMITED"
    return "LONGITUDINAL_SUPPORT_VALIDATED"


def support_within_window(support: dict, window: dict) -> bool:
    if support["rect_line_start"] < 0 or support["rect_bin_start"] < 0:
        return False
    if support["rect_line_end"] >= window["line_count"]:
        return False
    if support["rect_bin_end"] >= window["sample_count"]:
        return False
    return all(0 <= cell["row"] < window["line_count"]
               and 0 <= cell["col"] < window["sample_count"]
               for cell in support.get("support_cells") or [])


def project_displacement(east: float, north: float, range_vector, azimuth_vector):
    if range_vector is None or azimuth_vector is None:
        return None
    range_m = east * range_vector[0] + north * range_vector[1]
    azimuth_m = east * azimuth_vector[0] + north * azimuth_vector[1]
    return {"range_m": range_m, "azimuth_m": azimuth_m,
            "total_m": math.hypot(east, north)}


def uncertainty_class(value) -> str:
    if value is None:
        return "UNQUANTIFIED"
    if isinstance(value, dict) and value.get("classification"):
        return value["classification"]
    return "ESTIMATED"
