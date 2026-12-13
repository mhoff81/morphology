import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "code"))
import claims


class ClaimBoundaryTest(unittest.TestCase):
    def test_computational_validity_without_physical_attribution(self):
        self.assertEqual(
            claims.physical_attribution_claim(True, True, "ABSOLUTE_ATTRIBUTION_NOT_ESTABLISHED"),
            "NOT_ESTABLISHED")

    def test_geometric_association_without_scatterer_identity(self):
        self.assertEqual(claims.scatterer_identity_claim(True, False), "NOT_ESTABLISHED")

    def test_relative_longitudinal_consistency_without_absolute_attribution(self):
        self.assertEqual(
            claims.longitudinal_claim(True, True, "ABSOLUTE_ATTRIBUTION_NOT_ESTABLISHED"),
            "SUPPORTED_WITH_LIMITATIONS")

    def test_technically_compatible_p_without_physical_support_validation(self):
        self.assertEqual(
            claims.p_interpretation_claim(True, False, "ABSOLUTE_ATTRIBUTION_NOT_ESTABLISHED"),
            "NOT_ESTABLISHED")

    def test_valid_p_with_limited_absolute_attribution(self):
        self.assertEqual(
            claims.p_interpretation_claim(True, True, "ABSOLUTE_ATTRIBUTION_LIMITED"),
            "SUPPORTED_WITH_LIMITATIONS")

    def test_missing_railway_s_reference(self):
        self.assertEqual(claims.s_claim(False), "NOT_ASSESSABLE")
        self.assertEqual(claims.s_claim(True), "ASSESSABLE")

    def test_ocv_change_without_structural_state_evidence(self):
        self.assertEqual(claims.structural_inference_claim(True, False), "NOT_SUPPORTED")

    def test_independent_shm_evidence_present(self):
        self.assertEqual(claims.structural_inference_claim(True, True),
                         "SUPPORTED_WITH_LIMITATIONS")

    def test_historical_invalid_support(self):
        self.assertEqual(
            claims.historical_claim_requires_correction(True, True, True, True),
            "REQUIRES_CORRECTED_POPULATION")

    def test_corrected_diagnostic_observation(self):
        self.assertEqual(
            claims.physical_attribution_claim(True, True, "ABSOLUTE_ATTRIBUTION_LIMITED"),
            "SUPPORTED_WITH_LIMITATIONS")

    def test_unsupported_physical_claim(self):
        self.assertEqual(
            claims.physical_attribution_claim(False, False, "ABSOLUTE_ATTRIBUTION_VALIDATED"),
            "NOT_ESTABLISHED")

    def test_deterministic_serialization(self):
        first = {"b": 2, "a": [3, 1]}
        second = {"a": [3, 1], "b": 2}
        self.assertEqual(claims.sha256_json(first), claims.sha256_json(second))

    def test_freeze_boundary_integrity(self):
        forbidden = ("cdse", "sentinel", "subprocess", "urllib", "requests", "numpy")
        source = (Path(__file__).resolve().parents[1] / "code" / "claims.py").read_text().lower()
        for token in forbidden:
            self.assertNotIn(token, source)


if __name__ == "__main__":
    unittest.main()
