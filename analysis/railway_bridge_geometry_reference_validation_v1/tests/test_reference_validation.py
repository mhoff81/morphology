import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "code"))
import reference


class ReferenceValidationTest(unittest.TestCase):
    def test_wrong_bridge_match(self):
        self.assertEqual(reference.identity_match("4080", "4801", 8.5),
                         "NOT_ESTABLISHED")

    def test_nearby_parallel_railway_bridge(self):
        self.assertEqual(reference.identity_match("4800", "4801", 30.0),
                         "NOT_ESTABLISHED")

    def test_centerline_mistaken_for_footprint(self):
        self.assertEqual(reference.classify_footprint(False, False), "CENTERLINE_ONLY")
        self.assertNotEqual(reference.classify_footprint(False, False),
                            "VERIFIED_DECK_FOOTPRINT")

    def test_dtm_mistaken_for_deck_elevation(self):
        self.assertEqual(reference.classify_elevation(False, False, True),
                         "TERRAIN_ELEVATION_ONLY")
        self.assertNotEqual(reference.classify_elevation(False, False, True),
                            "ABSOLUTE_DECK_ELEVATION")

    def test_dsm_vegetation_contamination(self):
        self.assertEqual(reference.classify_elevation(False, False, True),
                         "TERRAIN_ELEVATION_ONLY")
        self.assertEqual(reference.classify_layover(False, True, False),
                         "NOT_ESTABLISHED")

    def test_ellipsoidal_orthometric_mismatch(self):
        self.assertEqual(reference.vertical_compatibility("EGM96", "EVRS2000", False),
                         "NOT_COMPARABLE")

    def test_missing_geoid_transformation(self):
        self.assertEqual(reference.vertical_compatibility("EGM96", "EVRS2000", False),
                         "NOT_COMPARABLE")
        self.assertEqual(reference.vertical_compatibility("EVRS2000", "EVRS2000", False),
                         "COMPARABLE")

    def test_missing_bridge_height(self):
        self.assertEqual(reference.classify_elevation(False, False, True),
                         "TERRAIN_ELEVATION_ONLY")
        self.assertEqual(reference.classify_layover(False, True, True),
                         "NOT_ESTABLISHED")

    def test_unverified_external_source(self):
        self.assertEqual(reference.classify_source_independence("UNKNOWN"),
                         "UNKNOWN_DEPENDENCY")
        self.assertEqual(reference.classify_source_independence("MAPPING"),
                         "INDEPENDENT_MAPPING_SOURCE")

    def test_geolocation_uncertainty(self):
        distance = reference.haversine_m(9.0, 48.0, 9.0001, 48.0)
        self.assertGreater(distance, 5.0)
        self.assertLess(distance, 10.0)

    def test_layover_ambiguity(self):
        self.assertEqual(reference.classify_layover(False, True, True),
                         "NOT_ESTABLISHED")
        shift = reference.height_sensitivity(33.724, 54)
        self.assertGreater(shift, 50)

    def test_deterministic_serialization(self):
        first = {"b": 2, "a": [3, 1]}
        second = {"a": [3, 1], "b": 2}
        self.assertEqual(reference.sha256_json(first), reference.sha256_json(second))

    def test_freeze_boundary_integrity(self):
        forbidden = ("cdse", "sentinel", "subprocess", "urllib", "requests")
        source = (Path(__file__).resolve().parents[1] / "code" / "reference.py").read_text().lower()
        for token in forbidden:
            self.assertNotIn(token, source)


if __name__ == "__main__":
    unittest.main()
