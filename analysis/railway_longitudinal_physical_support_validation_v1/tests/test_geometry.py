import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "code"))
import geometry


class GeometryTest(unittest.TestCase):
    def test_same_intended_target_different_realized_support(self):
        self.assertEqual(
            geometry.classification_intended(True, True, True),
            "INTENDED_TARGET_IDENTICAL")
        a = [{"lon": 9.0, "lat": 48.0}, {"lon": 9.0001, "lat": 48.0}]
        b = [{"lon": 9.0, "lat": 48.0002}, {"lon": 9.0001, "lat": 48.0002}]
        overlap = geometry.nearest_overlap(a, b, 5.0)
        self.assertLess(overlap["mean"], 1.0)

    def test_same_native_grid_different_physical_projection(self):
        self.assertEqual(
            geometry.classification_native("reg-a", "reg-a", (10, 20), (10, 20)),
            "GEOMETRICALLY_COMPARABLE")
        self.assertNotEqual(
            geometry.classification_native("reg-a", "reg-a", (10, 20), (10, 20)),
            "EXACT_NATIVE_CORRESPONDENCE")

    def test_different_native_grid_same_intended_target(self):
        self.assertEqual(
            geometry.classification_intended(True, True, True),
            "INTENDED_TARGET_IDENTICAL")
        self.assertEqual(
            geometry.classification_native("reg-a", "reg-b", (10, 20), (10, 20)),
            "CORRESPONDENCE_UNCERTAIN")

    def test_missing_bridge_height(self):
        self.assertEqual(
            geometry.classify_group(["COMPARABLE", "COMPARABLE", "COMPARABLE"],
                                    "NOT_ESTABLISHED", "VALIDATED"),
            "LONGITUDINAL_SUPPORT_LIMITED")

    def test_layover_ambiguity(self):
        shift_5m = geometry.height_range_shift_m(33.7, 5.0)
        self.assertGreater(shift_5m, 5.0)
        self.assertEqual(
            geometry.classify_group(["COMPARABLE"], "NOT_ESTABLISHED", "NOT_ESTABLISHED"),
            "LONGITUDINAL_SUPPORT_LIMITED")

    def test_pixel_center_mismatch(self):
        a = [{"lon": 9.0, "lat": 48.0}]
        b = [{"lon": 9.0, "lat": 48.00006}]  # about one azimuth pixel
        self.assertEqual(geometry.nearest_overlap(a, b, 1.0)["mean"], 0.0)
        self.assertEqual(geometry.nearest_overlap(a, b, 14.0)["mean"], 1.0)

    def test_crs_mismatch(self):
        self.assertEqual(
            geometry.classification_native("", "reg-b", (10, 20), (10, 20)),
            "NOT_COMPARABLE")

    def test_range_azimuth_reversal(self):
        geo = {"grid_points": [
            {"line": 0, "pixel": 0, "longitude": 9.0, "latitude": 48.0},
            {"line": 0, "pixel": 10, "longitude": 9.0, "latitude": 48.001},
            {"line": 10, "pixel": 0, "longitude": 9.001, "latitude": 48.0},
        ]}
        range_vector, azimuth_vector = geometry.local_range_azimuth_vectors(geo, 0, 0)
        self.assertIsNotNone(range_vector)
        displacement = geometry.project_displacement(100, 100, range_vector, azimuth_vector)
        self.assertGreater(abs(displacement["range_m"]), 0)
        self.assertGreater(abs(displacement["azimuth_m"]), 0)

    def test_registration_uncertainty(self):
        self.assertEqual(
            geometry.classification_native("reg-a", "reg-b", (10, 20), (10, 20)),
            "CORRESPONDENCE_UNCERTAIN")

    def test_support_clipping(self):
        support = {"rect_line_start": 0, "rect_line_end": 5,
                   "rect_bin_start": 0, "rect_bin_end": 5,
                   "support_cells": [{"row": 0, "col": 0}]}
        window = {"line_count": 4, "sample_count": 4}
        self.assertFalse(geometry.support_within_window(support, window))
        window["line_count"] = 6
        window["sample_count"] = 6
        self.assertTrue(geometry.support_within_window(support, window))

    def test_non_transitive_pairwise_comparability(self):
        statuses = ["COMPARABLE", "COMPARABLE", "NOT_COMPARABLE"]
        self.assertEqual(
            geometry.classify_group(statuses, "ESTABLISHED", "VALIDATED"),
            "LONGITUDINAL_SUPPORT_INVALID")

    def test_missing_independent_reference(self):
        self.assertEqual(
            geometry.classify_group(["COMPARABLE"], "ESTABLISHED", "NOT_ESTABLISHED"),
            "LONGITUDINAL_SUPPORT_LIMITED")

    def test_unknown_uncertainty(self):
        self.assertEqual(geometry.uncertainty_class(None), "UNQUANTIFIED")
        self.assertEqual(geometry.uncertainty_class({"classification": "DOCUMENTED"}),
                         "DOCUMENTED")

    def test_deterministic_serialization(self):
        first = {"b": 2, "a": [3, 1]}
        second = {"a": [3, 1], "b": 2}
        self.assertEqual(geometry.sha256_json(first), geometry.sha256_json(second))

    def test_freeze_boundary_integrity(self):
        # The geometry module exposes no SAR/OCV/P writer or downloader.
        forbidden = ("subprocess", "requests", "urllib", "curl", "cdse")
        source = (Path(__file__).resolve().parents[1] / "code" / "geometry.py").read_text().lower()
        for token in forbidden:
            self.assertNotIn(token, source)


if __name__ == "__main__":
    unittest.main()
