from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
CODE = HERE.parent / "code"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

import core  # noqa: E402
import analyses  # noqa: E402


def make_rows(per_class=10):
    rows = []
    for class_index, class_name in enumerate(core.CLASS_ORDER):
        for index in range(per_class):
            rows.append({
                "asset_id": f"{class_name}-{index}",
                "morphology_class": class_name,
                "feature_available": True,
                "A_median": 2.0 + class_index + index * 0.01,
                "F_median": 1.0 + index * 0.02,
                "S_median": 0.5 + class_index * 0.1,
                "D_median": 0.5 + index * 0.01,
                "length_m": 10.0 + index,
                "bridge_azimuth_deg": 10.0 * class_index,
                "orbit_direction": "ASCENDING" if index % 2 == 0 else "DESCENDING",
                "relative_orbit": str(10 + index % 3),
                "subswath": ["IW1", "IW2", "IW3"][index % 3],
                "incidence_mid_deg": 30.0 + index,
                "support_cells_median": 10.0 + index,
                "n_qualified_obs": 3 + index,
                "n_full_obs": 1 + index,
            })
    return rows


def test_asset_grouped_splitting_has_no_leakage():
    labels = [row["morphology_class"] for row in make_rows(10)]
    pairs, folds = core.outer_fold_pairs(labels, 5, "test|folds")
    seen = []
    for train, test in pairs:
        assert set(train).isdisjoint(test)
        seen.extend(test)
    assert sorted(seen) == list(range(len(labels)))
    assert len(folds) == 5


def test_class_stratification_distributes_classes():
    labels = [row["morphology_class"] for row in make_rows(10)]
    _pairs, folds = core.outer_fold_pairs(labels, 5, "test|strat")
    for fold in folds:
        counts = {class_name: 0 for class_name in core.CLASS_ORDER}
        for index in fold:
            counts[labels[index]] += 1
        assert all(counts[name] == 2 for name in core.CLASS_ORDER)


def test_missing_feature_handling_is_explicit():
    rows = make_rows(2)
    rows[0]["A_median"] = None
    rows[0]["feature_available"] = all(
        rows[0][name] is not None for name in core.PRIMARY_FEATURES)
    assert rows[0]["feature_available"] is False
    cohort = core.primary_cohort(rows)
    assert len(cohort) == len(rows) - 1
    assert all(row["feature_available"] for row in cohort)


def test_fold_local_scaling_uses_training_parameters():
    train = np.asarray([[0.0], [10.0]])
    test = np.asarray([[1000.0]])
    preprocessor = core.Preprocessor().fit(train, [True])
    transformed = preprocessor.transform(test)
    expected = (1000.0 - 5.0) / 5.0
    assert transformed[0, 0] == pytest.approx(expected)


def test_fold_local_imputation_uses_training_median():
    train = np.asarray([[0.0], [10.0], [np.nan]])
    test = np.asarray([[np.nan]])
    preprocessor = core.Preprocessor().fit(train, [True])
    transformed = preprocessor.transform(test)
    assert np.isfinite(transformed).all()
    # The imputed value is the training median (5.0); only that value is used.
    reference = preprocessor.transform(np.asarray([[5.0]]))
    assert transformed[0, 0] == pytest.approx(reference[0, 0])


def test_class_weights_are_balanced():
    y = np.asarray([0] * 10 + [1] * 2 + [2] * 4)
    weights = core.class_weights(y)
    effective = [weights[k] * np.sum(y == k) for k in range(core.K) if np.sum(y == k) > 0]
    assert len(set(round(value, 10) for value in effective)) == 1


def test_balanced_accuracy_macro_f1_top2_logloss_confusion():
    y = np.arange(core.K)
    probabilities = np.eye(core.K)
    metrics = core.classification_metrics(y, probabilities)
    assert metrics["balanced_accuracy"] == pytest.approx(1.0)
    assert metrics["macro_f1"] == pytest.approx(1.0)
    assert metrics["top2_accuracy"] == pytest.approx(1.0)
    assert metrics["log_loss"] < 1e-12
    assert np.trace(np.asarray(metrics["confusion_matrix"])) == core.K


def test_probability_normalization_is_enforced():
    y = np.asarray([0])
    with pytest.raises(core.IdentifiabilityError):
        core.classification_metrics(y, np.asarray([[0.5, 0.5, 0.0, 0.0, 0.0, 0.2]]))


def test_calibration_is_a_pure_function_of_predictions():
    y = np.asarray([0, 1, 2, 3, 4, 5])
    probabilities = np.eye(core.K) * 0.8 + 0.2 / core.K
    first = core.calibration_metrics(y, probabilities)
    second = core.calibration_metrics(y, probabilities.copy())
    assert first == second
    assert sum(bin_["count"] for bin_ in first["bins"]) == len(y)


def test_permutation_reproducibility_on_small_cohort():
    rows = make_rows(10)
    labels = [row["morphology_class"] for row in rows]
    observed = {
        "M0": {"metrics": {"balanced_accuracy": 0.16, "log_loss": 1.7}},
        "M1": {"metrics": {"balanced_accuracy": 0.40, "log_loss": 1.5}},
        "M2": {"metrics": {"balanced_accuracy": 0.25, "log_loss": 1.6}},
        "M3": {"metrics": {"balanced_accuracy": 0.42, "log_loss": 1.4}},
    }
    first = analyses.permutation_test(rows, labels, observed, "test|perm", replicates=2)
    second = analyses.permutation_test(rows, labels, observed, "test|perm", replicates=2)
    assert first["tests"] == second["tests"]


def test_manifest_ordering_is_deterministic():
    assert core.sha256_json({"b": 1, "a": 2}) == core.sha256_json({"a": 2, "b": 1})
    assert core.canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'
    assert core.canonical_json({"x": np.float64(1.5)}) == '{"x":1.5}'


def test_freeze_boundary_integrity():
    scripts = Path("/home/projects/erlking_mvp/paper3/scripts")
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import _ocv_reproducibility as repro
    from _research_paths import DEFAULT_RESEARCH_ROOT
    hashes = repro.preserved_hashes(DEFAULT_RESEARCH_ROOT)
    assert hashes["historical_analysis"]["sha256"] == \
        "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d"
    assert "morphology_identifiability_v1" in \
        repro.RELOCATED_ANALYSIS_STAGES
    assert "unknown_future_analysis" not in \
        repro.RELOCATED_ANALYSIS_STAGES
    relocated = repro.verify_relocated_analysis_stages(
        DEFAULT_RESEARCH_ROOT)
    assert relocated["status"] == "PASS"
