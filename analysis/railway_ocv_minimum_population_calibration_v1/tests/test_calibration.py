"""Tests for RAILWAY_OCV_MINIMUM_POPULATION_CALIBRATION_V1 (Phase A)."""
from __future__ import annotations

import inspect
import random
import sys
from pathlib import Path

import pytest

CODE = Path(__file__).resolve().parent.parent / "code"
sys.path.insert(0, str(CODE))

import build  # noqa: E402


@pytest.fixture(scope="module")
def data():
    contract, inventory, summary, assets, obs_by_asset = build.load_population()
    pop_inv, records, products = build.build_population_inventory(
        contract, inventory, summary, assets, obs_by_asset)
    morph = build.build_morphology_strata(records)
    length = build.build_length_strata(records)
    sizes = build.load_plan_sizes()
    product_list = sorted(products)
    bit = {p: i for i, p in enumerate(product_list)}
    product_index = {}
    for a in records:
        mask = 0
        for p in a["source_product_ids"]:
            mask |= (1 << bit[p])
        product_index[a["asset_id"]] = mask
    pop = build.Population(records, length, product_index)
    return {"pop": pop, "morph": morph, "length": length, "records": records,
            "products": products, "inventory": inventory, "summary": summary}


def test_population_accounting_exact(data):
    assert len(data["records"]) == 238
    assert sum(a["acquisition_count"] for a in data["records"]) == 25887
    assert len(data["products"]) == 2380


def test_rare_morphology_classes(data):
    m = data["morph"]
    assert m["class_counts"] == {"ARCH": 50, "BEAM": 16, "BOX_GIRDER": 22,
                                 "FRAME": 50, "PLATE_GIRDER": 50, "TRUSS": 50}
    assert set(m["rare_classes"]) == {"BEAM", "BOX_GIRDER"}


def test_empty_sampling_stratum_infeasible(data):
    pop = data["pop"]
    assert len(pop.cell_counts) == 24
    cand = build.build_candidate_sizes(pop)
    assert cand["results"]["20"]["overall"] == "DESIGN_INFEASIBLE"
    assert "CROSS_STRATUM_COVERAGE" in cand["results"]["20"]["design_infeasible_objectives"]
    assert cand["results"]["30"]["overall"] == "FEASIBLE"


def test_length_imbalance_and_strata(data):
    ls = data["length"]
    assert sum(ls["stratum_counts"].values()) == 238
    assert len(ls["strata_order"]) == 5
    bounds = ls["boundaries_m"]
    assert bounds["P25"] < bounds["P50"] < bounds["P75"] < bounds["P90"]
    assert ls["distribution_m"]["max"] == 1641.0


def test_missing_sar_channel_not_imputed(data):
    pop = data["pop"]
    # Some assets have only IW1, some IW1+IW2 etc; none is forced to all subswaths.
    sub_sets = {tuple(a["subswaths"]) for a in data["records"]}
    assert len(sub_sets) > 1
    assert all(isinstance(a["subswaths"], list) for a in data["records"])


def test_shared_source_products_and_unique_identity(data):
    pop = data["pop"]
    # Product IDs are deduplicated per asset; the global set is exactly 2380.
    for a in data["records"]:
        assert len(a["source_product_ids"]) == len(set(a["source_product_ids"]))
    rng = random.Random(build.stable_seed("test", "products"))
    idx = pop.sample("A_SRS", 75, rng)
    union = set()
    for i in idx:
        union |= pop.product_lists[i]
    mask = 0
    for i in idx:
        mask |= pop.products[i]
    assert mask.bit_count() == len(union)
    # Strong sharing: a 75-bridge sample touches far fewer than 75*mean products.
    assert len(union) < sum(len(pop.product_lists[i]) for i in idx)


def test_unavailable_source_preserved(data):
    av = build.build_observation_availability(data["records"], data["inventory"])
    assert len(av["per_asset"]) == 238
    assert av["assets_with_zero_source_evidence"] == 0
    fracs = [v["source_available_fraction"] for v in av["per_asset"].values()]
    assert min(fracs) < 1.0
    assert len(fracs) == 238  # no asset excluded


def test_low_observability_asset_retained(data):
    pop = data["pop"]
    low = min(range(pop.n), key=lambda i: pop.source_frac[i])
    rng = random.Random(build.stable_seed("test", "low"))
    # Low-observability assets remain eligible for sampling.
    idx = pop.sample("A_SRS", 238, rng)
    assert low in idx


def test_cost_aware_selection_ignores_ocv():
    src = inspect.getsource(build.Population._sample_cost_aware)
    for banned in ("median_A", "median_D", "median_F", "median_gamma2", "median_P"):
        assert banned not in src
    strat = build.build_sampling_strategies()
    assert strat["outcome_independence"]["historical_ocv_used"] is False


def test_unknown_corrected_variance(data):
    plan = build.build_precision_plan(data["pop"])
    assert plan["corrected_ocv_precision_status"] == "NOT_ESTABLISHED"
    assert plan["design_based_inventory_precision"]


def test_infeasible_size_not_forced(data):
    pop = data["pop"]
    with pytest.raises(ValueError):
        pop.sample("NOPE", 20, random.Random(1))
    assert pop.sample("C_MORPH_LENGTH_STRATIFIED", 20, random.Random(1)) is None


def test_deterministic_random_seed(data):
    pop = data["pop"]
    a = pop.sample("C_MORPH_LENGTH_STRATIFIED", 75,
                   random.Random(build.stable_seed("C", 75)))
    b = pop.sample("C_MORPH_LENGTH_STRATIFIED", 75,
                   random.Random(build.stable_seed("C", 75)))
    assert a == b
    c = pop.sample("C_MORPH_LENGTH_STRATIFIED", 75,
                   random.Random(build.stable_seed("C", 76)))
    assert a != c


def test_adaptive_stopping_logic(data):
    rule = build.build_stopping_rule()
    assert len(rule["conditions"]) == 7
    assert rule["all_required"] is True
    banned = " ".join(rule["prohibited_stopping_bases"]).lower()
    assert "historical" in banned and "p coverage" in banned
    plan = build.build_adaptive_phase_b(data["pop"], {"initial_size": 75,
                                                      "strategy": "C_MORPH_LENGTH_STRATIFIED",
                                                      "increment": 25})
    assert plan["maximum_sample_size"] == 238
    assert plan["no_minimum_declared_in_phase_a"] is True


def test_balanced_allocation_feasible():
    counts = {"A": 50, "B": 16, "C": 22, "D": 50, "E": 50, "F": 50}
    alloc = build.balanced_alloc(238, counts)
    assert alloc == counts
    alloc5 = build.allocate(30, counts, build.INFERENCE_FLOOR)
    assert alloc5 is not None and sum(alloc5.values()) == 30
    assert min(alloc5.values()) >= build.INFERENCE_FLOOR


def test_freeze_boundary_integrity():
    inputs = build.verify_inputs()
    assert inputs["input_integrity"] == "PASS"
    assert inputs["population"]["counts"]["assets"] == 238
    assert inputs["population"]["counts"]["source_products"] == 2380
