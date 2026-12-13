import importlib.util
import json
import sys
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]
CODE = STAGE / "code"
sys.path.insert(0, str(CODE))
spec = importlib.util.spec_from_file_location(
    "build_v2_continuation", CODE / "build_v2_continuation.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def synthetic_observation(**overrides):
    item = {
        "asset_id": "study-bridge:test",
        "geometry_version_id": "temp:geometry/0000000000000000",
        "observation_geometry_id": "track:ASCENDING:1:IW1",
        "acquisition_id": "acq:test",
        "acquisition_time": "2026-01-01T00:00:00Z",
        "orbit_direction": "ASCENDING",
        "relative_orbit": 1,
        "subswath": "IW1",
        "polarization": "VV",
        "geometry_sha256": "a" * 64,
        "support_status": "ACCEPTED",
        "support_cell_count": 4,
        "support_sha256": "b" * 64,
        "support_path": "supports/b.json",
        "mask_status": "AVAILABLE",
        "mask_cell_count": 2,
        "mask_sha256": "c" * 64,
        "mask_path": "masks/c.json",
        "n_masked": 2,
        "Gamma2": 0.9,
        "D": 1.0,
        "F": 1,
        "A": 2,
        "S": 0.5,
        "OCV_status": "AVAILABLE",
        "OCV_sha256": "d" * 64,
        "OCV_path": "observations/d.json",
        "geolocation_path": "provenance/geolocation/e.json",
        "geolocation_sha256": "e" * 64,
        "window_specification_path": "provenance/window_specifications/f.json",
        "window_specification_sha256": "f" * 64,
        "reproduction": {"A_pass": True, "D_pass": True, "F_pass": True,
                         "gamma2_pass": True},
    }
    item.update(overrides)
    return item


def test_s_forced_not_assessable():
    row = builder.normalize_observation(
        synthetic_observation(), "product", {"retrieved_source_sha256": "1" * 64},
        {"geometry_sha256": "a" * 64})
    assert row["S"] is None
    assert row["S_STATUS"] == "NOT_ASSESSABLE"
    assert row["S_REASON"] == "REFERENCE_GEOMETRY_NOT_ESTABLISHED"


def test_empty_mask_not_assessable_keeps_s():
    row = builder.normalize_observation(
        synthetic_observation(mask_status="NO_QUALIFIED_ECHO",
                              OCV_status="NOT_AVAILABLE",
                              mask_sha256=None, mask_path=None,
                              OCV_path=None, OCV_sha256=None,
                              A=None, D=None, F=None, Gamma2=None),
        "product", {}, {"geometry_sha256": "a" * 64})
    assert row["OCV_COMPUTATION_STATUS"] == "NOT_ASSESSABLE_EMPTY_MASK"
    assert row["A"] is None and row["Gamma2"] is None
    assert row["S"] is None and row["S_STATUS"] == "NOT_ASSESSABLE"


def test_p_not_forced_without_series():
    row = builder.normalize_observation(
        synthetic_observation(), "product", {"retrieved_source_sha256": "1" * 64},
        {"geometry_sha256": "a" * 64})
    inventory, p_artifact = builder.build_series_and_p(
        [row], {"observations": [], "series": [], "counts": {}})
    assert row["P"] is None
    assert row["P_status"] == "NOT_ASSESSABLE"
    assert row["P_reason"] == "NO_TECHNICALLY_COMPATIBLE_SERIES"
    assert p_artifact["P_computed_count"] == 0
    assert inventory["counts"]["series"] == 0


def test_claim_boundary_never_passes_unknown_attribution():
    row = builder.normalize_observation(
        synthetic_observation(), "product", {"retrieved_source_sha256": "1" * 64},
        {"geometry_sha256": "a" * 64})
    validity = builder.build_scientific_validity([row])
    assert validity["absolute_physical_attribution"] == "NOT_ESTABLISHED"
    assert validity["physical_scatterer_identity"] == "NOT_ESTABLISHED"
    assert validity["structural_damage_inferred"] is False
    assert validity["structural_safety_inferred"] is False


def test_population_and_inventory_contract():
    pop = builder.load_population()
    products = builder.load_product_manifests()
    plans = builder.load_plans()
    observations_index, _ = builder.plan_index(plans)
    population = builder.build_population_contract(pop, products)
    inventory = builder.build_source_inventory(pop, products, plans,
                                               observations_index)
    assert population["counts"]["assets"] == 238
    assert population["counts"]["observations"] == 25887
    assert population["counts"]["distinct_source_products"] == 2380
    assert population["counts"]["unresolved_inventory_records"] == 43
    assert inventory["counts"]["observation_records"] == 25887
    assert inventory["counts"]["source_products"] == 2380
    assert inventory["counts"]["unresolved_inventory_records"] == 43
    assert inventory["unresolved_excluded_from_accounting"] is False


def test_execution_plan_is_deterministic_and_single_product():
    pop = builder.load_population()
    products = builder.load_product_manifests()
    plans = builder.load_plans()
    observations_index, _ = builder.plan_index(plans)
    inventory = builder.build_source_inventory(pop, products, plans,
                                               observations_index)
    plan = builder.build_execution_plan(pop, products, plans, inventory)
    ids = [row["source_product_id"] for row in plan["products"]]
    assert ids == sorted(ids)
    partitions = builder.build_partitions(plan)
    assert partitions["max_concurrent_source_products"] == 1
    assert partitions["duplicate_concurrent_product"] is False
    assert partitions["workers"]["SAR_IO_WORKERS"] == 1
    assert partitions["workers"]["OCV_COMPUTE_WORKERS"] == 8


def test_resource_formula_is_per_product_not_cumulative():
    preflight = builder.build_resource_preflight()
    formula = preflight["formula"]
    assert formula["REQUIRED_BYTES"] == (
        builder.TEMPORARY_SOURCE_BYTES +
        builder.MAX_DURABLE_S_EVIDENCE_BYTES +
        builder.PENDING_OUTPUT_BYTES +
        builder.CHECKPOINT_BYTES +
        builder.SAFETY_RESERVE_BYTES)
    assert preflight["cumulative_volume_used_as_peak"] is False
    assert preflight["full_population_source_volume_bytes"] > 3_000_000_000_000


def test_sparse_budget_is_bounded():
    coverage, budget = builder.build_sparse_artifacts(
        [builder.normalize_observation(
            synthetic_observation(), "product",
            {"retrieved_source_sha256": "1" * 64},
            {"geometry_sha256": "a" * 64})])
    assert coverage["EVIDENCE_MODE"] == "BEST_EFFORT"
    assert budget["MAX_DURABLE_S_EVIDENCE_BYTES"] == 2_000_000_000
    assert budget["committed_bytes"] <= budget["MAX_DURABLE_S_EVIDENCE_BYTES"]
    assert budget["overshoot"] is False
    assert budget["evidence_failure_invalidates_ocv"] is False


def test_canonical_hash_is_stable():
    body = {"b": [1, 2, 3], "a": {"x": "y"}}
    assert builder.sha256_json(body) == builder.sha256_json(
        {"a": {"x": "y"}, "b": [1, 2, 3]})
    assert builder.sha256_json(body) != builder.sha256_json(
        {"a": {"x": "y"}, "b": [1, 2, 4]})
