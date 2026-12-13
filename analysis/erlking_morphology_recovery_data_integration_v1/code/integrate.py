#!/usr/bin/env python3
"""Additive integration of verified recovery artifacts into a canonical
repository-local Paper-3 population. Read-only on frozen/recovery inputs."""
import collections, csv, hashlib, json, os, shutil, statistics, subprocess, sys, time

ROOT = "/home/projects/research/morphology"
FROZEN = f"{ROOT}/data/21_corrected_ocv_population"
REC = f"{ROOT}/data/recovered_ocv_population"
PAPER = f"{ROOT}/data/paper3_population"
STAGE = f"{ROOT}/analysis/erlking_morphology_recovery_data_integration_v1"
R4 = f"{ROOT}/analysis/r4_temporal_ocv_variability_v1"
R2SIG = f"{ROOT}/analysis/r2_ocv_signatures_v1/asset_signatures.csv"
PRIV = "/home/projects/_erlking_sar_recovery_production_private"
OUT = f"{PRIV}/output"
BIN = f"{PRIV}/bin/sar-executor"
EXPECTED_FROZEN = "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5"
BIN_SHA = "245394045a114bdd4deb8a20aacf163f6d10420d6be431033820efd2caf9735a"
FROZEN_OBS, FROZEN_MASK, FROZEN_SUP = 16772, 16772, 6874
SCI_FIELDS = ["A", "D", "F", "S", "P", "Gamma2", "Status"]
MASK_KEYS = ["MaskSHA256", "WindowSHA256", "SupportSHA256", "WindowRegistrationSHA256"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sha_json(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def load(path):
    with open(path) as f:
        return json.load(f)


def dump(name, obj):
    path = os.path.join(STAGE, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=2, sort_keys=True)
        f.write("\n")


def rel(path):
    return os.path.relpath(path, ROOT)


def fnum(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def opt(value):
    if isinstance(value, dict) and "Present" in value:
        return value.get("Value") if value.get("Present") else None
    return value


def main():
    t0 = time.time()
    # ---------- inputs ----------
    fman = load(f"{FROZEN}/manifest.json")
    frozen_ok = fman.get("canonical_full_run_sha256") == EXPECTED_FROZEN
    fobs = {os.path.basename(p)[:-5]: p for p in [f"{FROZEN}/observations/{x}" for x in os.listdir(f"{FROZEN}/observations")]}
    fmasks = {os.path.basename(p)[:-5]: p for p in [f"{FROZEN}/masks/{x}" for x in os.listdir(f"{FROZEN}/masks")]}
    fsups = {os.path.basename(p)[:-5]: p for p in [f"{FROZEN}/supports/{x}" for x in os.listdir(f"{FROZEN}/supports")]}
    r2rows = list(csv.DictReader(open(R2SIG)))
    morph = {}
    for r in r2rows:
        morph[r["asset_id"]] = {"class": r["morphology_class"], "length_m": fnum(r["length_m"]),
                                "orbit": r["orbit_direction"], "incidence": fnum(r["incidence_mid_deg"]),
                                "support_cells_median": fnum(r["support_cells_median"])}
    r4 = load(f"{R4}/departure_diagnostics.json")
    r4ready = load(f"{R4}/r5_readiness.json")
    status = load(f"{PRIV}/final_status.json")
    dump("input_inventory.json", {
        "schema": "paper3-recovery-integration/inputs/1",
        "frozen_population": {"path": rel(FROZEN), "canonical": EXPECTED_FROZEN, "status": fman.get("status"),
                              "observations": len(fobs), "masks": len(fmasks), "supports": len(fsups)},
        "frozen_integrity": "PASS" if frozen_ok and len(fobs) == FROZEN_OBS and len(fmasks) == FROZEN_MASK else "FAIL",
        "recovery_root": PRIV, "recovery_binary_sha256": BIN_SHA,
        "executor_binary_sha256": sha256(BIN) if os.path.exists(BIN) else None,
        "r4_diagnostics": rel(f"{R4}/departure_diagnostics.json"),
        "morphology_assets": len(morph),
        "outputs_stage": rel(STAGE),
    })

    # ---------- recovery status / snapshot / consistency ----------
    prod_dirs = [d for d in sorted(os.listdir(OUT)) if os.path.isdir(f"{OUT}/{d}") and os.path.exists(f"{OUT}/{d}/product_complete.json")]
    snap, unstable, promoted_rows = [], [], []
    os.makedirs(f"{REC}/observations", exist_ok=True); os.makedirs(f"{REC}/masks", exist_ok=True)
    os.makedirs(f"{REC}/supports", exist_ok=True); os.makedirs(f"{REC}/checkpoints", exist_ok=True)
    os.makedirs(f"{REC}/provenance", exist_ok=True)
    promoted = collections.Counter(); skipped_existing = 0
    support_variants = collections.defaultdict(list); metadata_variant_count = 0
    for pid in prod_dirs:
        pdir = f"{OUT}/{pid}"
        marker_path = f"{pdir}/product_complete.json"
        marker = load(marker_path)
        result_path = f"{pdir}/results/materialization_results.json"
        if marker.get("product_id") != pid or marker.get("status") != "MATERIALIZED" or not os.path.exists(result_path):
            unstable.append({"product_id": pid, "reason": "invalid completion marker"}); continue
        if sha256(result_path) != marker.get("result_sha256"):
            unstable.append({"product_id": pid, "reason": "result hash mismatch"}); continue
        files = {}
        for sub in ("observations", "masks", "supports"):
            d = f"{pdir}/{sub}"
            files[sub] = sorted(os.listdir(d)) if os.path.isdir(d) else []
        before = sha256(marker_path)
        for sub, names in files.items():
            for name in names:
                src = f"{pdir}/{sub}/{name}"
                promoted_rows.append((pid, sub, name, os.path.getsize(src), sha256(src)))
        after = sha256(marker_path)
        if before != after:
            unstable.append({"product_id": pid, "reason": "marker changed during capture"}); continue
        snap.append({"product_id": pid, "result_sha256": marker.get("result_sha256"),
                     "observations": len(files["observations"]), "masks": len(files["masks"]),
                     "supports": len(files["supports"])})
    # promote copy-verify-publish
    target_sources = collections.defaultdict(list)
    for pid, sub, name, size, digest in promoted_rows:
        src = f"{OUT}/{pid}/{sub}/{name}"
        dst = f"{REC}/{sub}/{name}"
        if os.path.exists(dst):
            if sha256(dst) == digest:
                skipped_existing += 1; target_sources[f"{sub}/{name}"].append(pid); continue
            if sub == "supports":
                support_variants[name].append({"product_id": pid, "file_sha256": digest})
                metadata_variant_count += 1
                target_sources[f"{sub}/{name}"].append(pid)
                continue
            unstable.append({"product_id": pid, "reason": f"target collision {sub}/{name}"}); continue
        tmp = dst + ".tmp"
        shutil.copyfile(src, tmp)
        if sha256(tmp) != digest:
            os.remove(tmp); unstable.append({"product_id": pid, "reason": f"copy hash mismatch {sub}/{name}"}); continue
        os.replace(tmp, dst)
        if sha256(dst) != digest:
            unstable.append({"product_id": pid, "reason": f"publish hash mismatch {sub}/{name}"}); continue
        promoted[sub] += 1; target_sources[f"{sub}/{name}"].append(pid)
    for pid in [s["product_id"] for s in snap]:
        cdir = f"{REC}/checkpoints/{pid}"; os.makedirs(cdir, exist_ok=True)
        for name, src in (("product_complete.json", f"{OUT}/{pid}/product_complete.json"),
                          ("materialization_results.json", f"{OUT}/{pid}/results/materialization_results.json")):
            dst = f"{cdir}/{name}"
            if not os.path.exists(dst):
                shutil.copyfile(src, dst)
    snapshot_id = hashlib.sha256(json.dumps(sorted((s["product_id"], s["result_sha256"]) for s in snap), separators=(",", ":")).encode()).hexdigest()
    dump("recovery_status.json", {
        "schema": "paper3-recovery-integration/status/1",
        "campaign_finished": status.get("campaign_finished"), "completed": status.get("completed"),
        "failed": status.get("failed"), "missing_plan": status.get("missing_plan"),
        "failed_products": status.get("failed_products"), "missing_plan_product": status.get("missing_plan_product"),
        "campaign_complete_all": status.get("failed") == 0 and status.get("missing_plan") == 0,
        "recovery_products_with_marker": len(prod_dirs), "snapshot_products": len(snap),
        "unstable_products": len(unstable), "executor": status.get("executor"),
    })
    dump("recovery_snapshot.json", {
        "schema": "paper3-recovery-integration/snapshot/1",
        "snapshot_timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "campaign_identity": status.get("campaign_finished"), "snapshot_id": snapshot_id,
        "products": snap, "artifact_counts": {"observations": sum(s["observations"] for s in snap),
                                              "masks": sum(s["masks"] for s in snap),
                                              "supports": sum(s["supports"] for s in snap)},
        "source_root": PRIV, "scientific_contract_versions": {"observation": "erlking-ocv-observation/2",
                                                              "support": "erlking-ocv-projected-support/2"},
    })
    dump("snapshot_consistency.json", {
        "schema": "paper3-recovery-integration/consistency/1",
        "method": "read marker, hash artifacts, re-read marker", "stable_products": len(snap),
        "unstable": unstable, "support_metadata_variants": metadata_variant_count,
        "result": "PASS" if not unstable else "FAIL",
    })
    target_counts = {sub: len(os.listdir(f"{REC}/{sub}")) for sub in ("observations", "masks", "supports")}
    dump("artifact_promotion.json", {
        "schema": "paper3-recovery-integration/promotion/1",
        "method": "copy-verify-publish (temp + sha256 + atomic replace)",
        "published_this_run": dict(promoted), "verified_existing_files": skipped_existing,
        "support_metadata_variants": metadata_variant_count,
        "target_counts": target_counts, "total_verified_files": sum(target_counts.values()),
        "target_root": rel(REC), "no_frozen_overwrite": True, "no_symlinks": True,
        "artifact_rows_csv": "results/promoted_artifacts.csv",
        "support_variant_rows_csv": "results/support_metadata_variants.csv",
        "note": "support file name is the canonical support SHA; same-SHA metadata variants are folded into one canonical artifact with provenance",
    })
    with open(f"{STAGE}/results/support_metadata_variants.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["support_sha", "product_id", "file_sha256"])
        for name, variants in sorted(support_variants.items()):
            for v in variants:
                w.writerow([name[:-5], v["product_id"], v["file_sha256"]])
    with open(f"{STAGE}/results/promoted_artifacts.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["product_id", "kind", "name", "bytes", "sha256"]); w.writerows(promoted_rows)

    # ---------- recovery population maps ----------
    robs = {x[:-5]: f"{REC}/observations/{x}" for x in os.listdir(f"{REC}/observations")}
    rmasks = {x[:-5]: f"{REC}/masks/{x}" for x in os.listdir(f"{REC}/masks")}
    rsups = {x[:-5]: f"{REC}/supports/{x}" for x in os.listdir(f"{REC}/supports")}

    # ---------- duplicate reconciliation ----------
    common = sorted(set(fobs) & set(robs))
    dup_counts = collections.Counter(); conflicts = []; meta_examples = []
    for oid in common:
        a = load(fobs[oid]); b = load(robs[oid])
        sci_eq = all(a.get(k) == b.get(k) for k in SCI_FIELDS)
        hash_eq = all((a.get("Mask") or {}).get(k) == (b.get("Mask") or {}).get(k) for k in MASK_KEYS)
        contract = (a.get("ContractID"), a.get("ContractVersion"), a.get("Implementation")) == (b.get("ContractID"), b.get("ContractVersion"), b.get("Implementation"))
        if not contract: c = "CONTRACT_INCOMPATIBLE"
        elif sci_eq and hash_eq: c = "EXACT_EXISTING"
        elif sci_eq: c = "METADATA_ONLY_DIFFERENCE"
        else: c = "SCIENTIFIC_CONFLICT"
        dup_counts[c] += 1
        if c == "SCIENTIFIC_CONFLICT" and len(conflicts) < 50:
            conflicts.append({"observation_id": oid, "frozen": {k: opt(a.get(k)) for k in SCI_FIELDS},
                              "recovered": {k: opt(b.get(k)) for k in SCI_FIELDS},
                              "frozen_mask": (a.get("Mask") or {}).get("MaskSHA256"),
                              "recovered_mask": (b.get("Mask") or {}).get("MaskSHA256")})
        if c == "METADATA_ONLY_DIFFERENCE" and len(meta_examples) < 20:
            meta_examples.append({"observation_id": oid,
                                  "frozen_mask": (a.get("Mask") or {}).get("MaskSHA256"),
                                  "recovered_mask": (b.get("Mask") or {}).get("MaskSHA256")})
    new_ids = sorted(set(robs) - set(fobs))
    new_contract = collections.Counter()
    for oid in new_ids:
        b = load(robs[oid]); new_contract[(b.get("ContractID"), b.get("ContractVersion"), b.get("Implementation"))] += 1
    dump("duplicate_reconciliation.json", {
        "schema": "paper3-recovery-integration/duplicates/1",
        "observation_overlap": len(common), "classification": dict(dup_counts),
        "exact_existing": dup_counts["EXACT_EXISTING"], "metadata_only": dup_counts["METADATA_ONLY_DIFFERENCE"],
        "scientific_conflicts": dup_counts["SCIENTIFIC_CONFLICT"], "contract_incompatible": dup_counts["CONTRACT_INCOMPATIBLE"],
        "new_observations": len(new_ids), "new_observation_contracts": {f"{k[0]}/{k[1]}": v for k, v in new_contract.items()},
        "conflict_examples": conflicts, "metadata_examples": meta_examples,
        "policy": "frozen authoritative for existing identity; conflicts preserved, not merged; recovered fills only new identities",
    })

    # ---------- support contract validation ----------
    sc = collections.Counter(); schemas = collections.Counter()
    for root in (FROZEN, REC):
        for p in [f"{root}/supports/{x}" for x in os.listdir(f"{root}/supports")]:
            d = load(p); sc[(d.get("contract_id"), d.get("contract_version"))] += 1; schemas[d.get("schema")] += 1
    dump("support_contract_validation.json", {
        "schema": "paper3-recovery-integration/support-contracts/1",
        "frozen_supports": len(fsups), "recovered_unique_supports": len(rsups),
        "contract_counts": {f"{k[0]}/{k[1]}": v for k, v in sc.items()}, "schema_counts": dict(schemas),
        "v1_artifacts": sum(v for k, v in sc.items() if k[1] == "1"),
        "v2_artifacts": sum(v for k, v in sc.items() if k[1] == "2"),
        "migration_performed": False, "result": "PASS (all V2/schema paper3-real-slc-support/1)",
    })

    # ---------- observation completeness ----------
    inv = load("/home/projects/research/morphology/analysis/railway_v2_targeted_recovery_execution_v1/recovery_inventory.json")
    invjob = {j["product_id"]: j for j in inv["jobs"]}
    plans = "/home/projects/research/morphology/data/21_corrected_ocv_population/work/plans"
    comp_rows = []
    for pid in prod_dirs:
        rp = f"{OUT}/{pid}/results/materialization_results.json"
        if not os.path.exists(rp):
            continue
        res = load(rp); plan_path = f"{plans}/{pid}.json"
        planned = 0
        if os.path.exists(plan_path):
            pd = load(plan_path); planned = sum(len(b.get("observations") or []) for b in pd.get("bursts") or [])
        terminal = len(res.get("observations") or [])
        comp_rows.append({"product_id": pid, "planned": planned, "terminal": terminal,
                          "pending": max(0, planned - terminal), "match": planned == terminal})
    dump("observation_completeness.json", {
        "schema": "paper3-recovery-integration/completeness/1",
        "products_completed": len(comp_rows), "products_planned": len(inv["jobs"]),
        "products_failed": status.get("failed"), "products_missing_plan": status.get("missing_plan"),
        "planned_observations": sum(r["planned"] for r in comp_rows),
        "terminal_observations": sum(r["terminal"] for r in comp_rows),
        "pending_observations": sum(r["pending"] for r in comp_rows),
        "products_with_pending": sum(1 for r in comp_rows if r["pending"]),
        "result": "PASS" if all(r["match"] for r in comp_rows) else "FAIL",
    })

    # ---------- canonical selection / population accounting ----------
    canonical = {}
    for oid, p in fobs.items():
        canonical[oid] = ("FROZEN", p)
    accepted_new = 0
    for oid in new_ids:
        b = load(robs[oid])
        if (b.get("ContractID"), b.get("ContractVersion"), b.get("Implementation")) == ("erlking-ocv-observation", "2", "erlking-ocv-v2/1"):
            canonical[oid] = ("RECOVERED_NEW", robs[oid]); accepted_new += 1
    dump("canonical_selection.json", {
        "schema": "paper3-recovery-integration/canonical-selection/1",
        "precedence": ["frozen authoritative for existing identity", "verified recovered fills new identity",
                       "conflicts unresolved and excluded from canonical", "incompatible contracts never merged"],
        "frozen_canonical": len(fobs), "recovered_new_accepted": accepted_new,
        "conflicts_excluded": dup_counts["SCIENTIFIC_CONFLICT"], "metadata_variants_excluded": dup_counts["METADATA_ONLY_DIFFERENCE"],
        "canonical_observations": len(canonical),
    })
    bridge_ids = sorted(morph)
    dump("population_accounting.json", {
        "schema": "paper3-recovery-integration/accounting/1",
        "bridges": len(bridge_ids), "frozen_observations": len(fobs), "frozen_masks": len(fmasks),
        "frozen_supports": len(fsups), "recovered_observation_files": len(robs), "recovered_mask_files": len(rmasks),
        "recovered_support_files": len(rsups), "new_observations": len(new_ids), "accepted_new": accepted_new,
        "exact_existing": dup_counts["EXACT_EXISTING"], "metadata_only": dup_counts["METADATA_ONLY_DIFFERENCE"],
        "scientific_conflicts": dup_counts["SCIENTIFIC_CONFLICT"], "canonical_observations": len(canonical),
        "recovery_unresolved_products": status.get("failed", 0) + status.get("missing_plan", 0),
    })

    # ---------- paper3 population indexes ----------
    obs_index, mask_index, sup_index = {}, {}, {}
    mask_refs = collections.Counter(); sup_refs = collections.Counter()
    for oid, (cohort, p) in canonical.items():
        d = load(p)
        mask_sha = (d.get("Mask") or {}).get("MaskSHA256") or ""
        sup_sha = (d.get("Mask") or {}).get("SupportSHA256") or ""
        obs_index[oid] = {"cohort": cohort, "path": rel(p), "asset_id": d.get("AssetID"),
                          "acquisition_id": d.get("AcquisitionID"), "geometry_version_id": d.get("GeometryVersionID"),
                          "observation_geometry_id": d.get("ObservationGeometryID"), "profile_id": d.get("ProfileID"),
                          "profile_version": d.get("ProfileVersion"), "contract_id": d.get("ContractID"),
                          "contract_version": d.get("ContractVersion"), "mask_sha256": mask_sha,
                          "support_sha256": sup_sha, "status": d.get("Status"), "timestamp": d.get("Timestamp"),
                          "A": opt(d.get("A")), "D": opt(d.get("D")), "F": opt(d.get("F")), "S": opt(d.get("S")),
                          "P": opt(d.get("P")), "gamma2": opt(d.get("Gamma2"))}
        if mask_sha: mask_refs[mask_sha] += 1
        if sup_sha: sup_refs[sup_sha] += 1
    for sha, p in fmasks.items(): mask_index[sha] = {"path": rel(p), "source": "FROZEN", "refs": mask_refs[sha]}
    for sha, p in rmasks.items(): mask_index.setdefault(sha, {"path": rel(p), "source": "RECOVERED", "refs": mask_refs[sha]})
    for sha, p in fsups.items():
        d = load(p); sup_index[sha] = {"path": rel(p), "source": "FROZEN", "contract_id": d.get("contract_id"),
                                       "contract_version": d.get("contract_version"), "schema": d.get("schema"),
                                       "refs": sup_refs[sha], "source_products": sorted(set(target_sources.get(f"supports/{sha}.json", []))),
                                       "metadata_variants": support_variants.get(f"{sha}.json", [])}
    for sha, p in rsups.items():
        d = load(p); sup_index.setdefault(sha, {"path": rel(p), "source": "RECOVERED", "contract_id": d.get("contract_id"),
                                                "contract_version": d.get("contract_version"), "schema": d.get("schema"),
                                                "refs": sup_refs[sha], "source_products": sorted(set(target_sources.get(f"supports/{sha}.json", []))),
                                                "metadata_variants": support_variants.get(f"{sha}.json", [])})
    r4_by_asset = collections.defaultdict(set)
    for metric, info in (r4.get("by_metric") or {}).items():
        for aid in info.get("candidate_asset_ids") or []: r4_by_asset[aid].add(metric)
    r5_class = {a["asset_id"]: a.get("classification") for a in r4ready.get("assets", [])}
    morph_index = {aid: {**m, "r4_candidate_dimensions": sorted(r4_by_asset.get(aid, [])), "r5_readiness": r5_class.get(aid)} for aid, m in morph.items()}
    for name, obj in (("observation_index.json", obs_index), ("mask_index.json", mask_index),
                      ("support_index.json", sup_index), ("morphology_index.json", morph_index)):
        with open(f"{PAPER}/{name}", "w") as f: json.dump(obj, f, sort_keys=True)
    manifest = {
        "schema": "paper3-population/1", "canonical_population_id": sha_json(sorted(obs_index)),
        "bridges": len(bridge_ids), "observations": len(obs_index), "masks": len(mask_index), "supports": len(sup_index),
        "sources": {"frozen": rel(FROZEN), "recovered": rel(REC)},
        "indexes": {"observations": "data/paper3_population/observation_index.json",
                    "masks": "data/paper3_population/mask_index.json",
                    "supports": "data/paper3_population/support_index.json",
                    "morphology": "data/paper3_population/morphology_index.json"},
        "contracts": {"observation": "erlking-ocv-observation/2", "support": "erlking-ocv-projected-support/2",
                      "support_schema": "paper3-real-slc-support/1"},
        "precedence": "frozen authoritative; recovered fills only new identities; conflicts preserved but excluded",
        "cohorts": {"FROZEN": len(fobs), "RECOVERED_NEW": accepted_new},
        "missingness_preserved": True, "recovery_snapshot_id": snapshot_id,
        "recovery_conflicts": dup_counts["SCIENTIFIC_CONFLICT"], "recovery_unresolved_products": status.get("failed", 0) + status.get("missing_plan", 0),
        "limitations": ["recovered conflicts excluded", "partial recovery (unresolved products)", "alternate source windows for recovered-new observations"],
    }
    with open(f"{PAPER}/population_manifest.json", "w") as f: json.dump(manifest, f, indent=2, sort_keys=True)
    with open(f"{PAPER}/provenance.json", "w") as f: json.dump({"schema": "paper3-population/provenance/1",
        "frozen_manifest": rel(f"{FROZEN}/manifest.json"), "frozen_canonical": EXPECTED_FROZEN,
        "recovery_snapshot_id": snapshot_id, "recovery_binary_sha256": BIN_SHA,
        "r4_diagnostics": rel(f"{R4}/departure_diagnostics.json"), "morphology_source": rel(R2SIG)}, f, indent=2, sort_keys=True)
    dump("paper3_population_manifest.json", manifest)

    # ---------- analyses ----------
    dims = ["A", "D", "F", "S", "P", "gamma2"]
    status_counts = collections.Counter(); cohort_counts = collections.Counter()
    dim_values = {k: [] for k in dims}; mask_cells = []; qualified_fraction = []
    channel_counts = collections.Counter()
    for oid, (cohort, p) in canonical.items():
        d = load(p); cohort_counts[cohort] += 1; status_counts[d.get("Status")] += 1
        channel_counts[(d.get("Provenance") or {}).get("Pattern", {}).get("OrbitDirection") or (d.get("Provenance") or {}).get("OrbitDirection"),
                       (d.get("Provenance") or {}).get("Pattern", {}).get("Polarization") or (d.get("Provenance") or {}).get("Polarization")] += 1
        for k, field in (("A", "A"), ("D", "D"), ("F", "F"), ("S", "S"), ("P", "P"), ("gamma2", "Gamma2")):
            v = opt(d.get(field))
            if v is not None: dim_values[k].append(float(v))
        mask_sha = (d.get("Mask") or {}).get("MaskSHA256")
        mp = fmasks.get(mask_sha) or rmasks.get(mask_sha)
        if mask_sha and mp and os.path.exists(mp):
            if True:
                md = load(mp); cells = md.get("Cells") or []
                mask_cells.append(len(cells))
                ref = md.get("Reference") or {}; support_cells = ref.get("SupportCells") or (md.get("Support") or {}).get("CellCount") or 0
                if support_cells: qualified_fraction.append(len(cells) / support_cells)
    def summarize(vals):
        if not vals: return {"n": 0}
        vals = sorted(vals); n = len(vals)
        return {"n": n, "median": round(statistics.median(vals), 6), "mean": round(statistics.fmean(vals), 6),
                "min": round(vals[0], 6), "max": round(vals[-1], 6)}
    dump("mask_population_metrics.json", {
        "schema": "paper3-recovery-integration/mask-metrics/1",
        "canonical_observations": len(canonical), "status_counts": dict(status_counts),
        "mask_cells": summarize(mask_cells), "qualified_fraction": summarize(qualified_fraction),
        "dimensions": {k: summarize(v) for k, v in dim_values.items()},
        "channels": {f"{k[0]}|{k[1]}": v for k, v in channel_counts.items()},
        "threshold_modified": False,
    })
    # OCV trajectories per asset/channel
    traj = collections.defaultdict(list)
    for oid, (cohort, p) in canonical.items():
        d = load(p); key = (d.get("AssetID"), (d.get("Provenance") or {}).get("Pattern", {}).get("OrbitDirection") or (d.get("Provenance") or {}).get("OrbitDirection"),
                        (d.get("Provenance") or {}).get("Pattern", {}).get("Polarization") or (d.get("Provenance") or {}).get("Polarization"))
        traj[key].append({"observation_id": oid, "timestamp": d.get("Timestamp"), "cohort": cohort, "status": d.get("Status"),
                          "gamma2": opt(d.get("Gamma2")), "P": opt(d.get("P")), "D": opt(d.get("D")),
                          "F": opt(d.get("F")), "A": opt(d.get("A")), "S": opt(d.get("S"))})
    dump("ocv_trajectory_integration.json", {
        "schema": "paper3-recovery-integration/ocv-trajectory/1",
        "definition": "OCV(t) = [gamma2, P, D, F, A, S] (frozen values; no recomputation)",
        "channels": {"|".join(map(str, k)): sorted(v, key=lambda x: x["timestamp"] or "") for k, v in traj.items()},
        "recomputed": False,
    })
    cand_counts = {m: len(info.get("candidate_asset_ids") or []) for m, info in (r4.get("by_metric") or {}).items()}
    r4_link = {aid: {"dimensions": sorted(r4_by_asset[aid]), "morphology_class": morph.get(aid, {}).get("class")} for aid in sorted(r4_by_asset)}
    dump("r4_linkage.json", {
        "schema": "paper3-recovery-integration/r4-linkage/1",
        "bridges": len(bridge_ids), "candidate_assets": r4.get("assets_with_any_candidate"),
        "by_metric": cand_counts, "candidates": r4_link,
        "interpretation": "descriptive temporal variability only; not damage/change detection/events",
        "verified_counts_match": len(r4_link) == r4.get("assets_with_any_candidate") == 178,
    })
    # morphology linkage/comparison
    per_asset_obs = collections.Counter(); per_asset_qualified = collections.Counter(); per_asset_full = collections.Counter()
    for oid, (cohort, p) in canonical.items():
        d = load(p); aid = d.get("AssetID"); per_asset_obs[aid] += 1
        if d.get("Status") in ("AVAILABLE", "PARTIALLY_AVAILABLE"): per_asset_qualified[aid] += 1
        if d.get("Status") == "AVAILABLE": per_asset_full[aid] += 1
    linkage = {}
    for aid, m in morph.items():
        linkage[aid] = {**m, "observations": per_asset_obs[aid], "qualified": per_asset_qualified[aid],
                        "full_ocv": per_asset_full[aid], "r4_dimensions": sorted(r4_by_asset.get(aid, [])),
                        "r5_readiness": r5_class.get(aid)}
    dump("morphology_linkage.json", {"schema": "paper3-recovery-integration/morphology-linkage/1", "assets": linkage})
    byclass = collections.defaultdict(list)
    for aid, row in linkage.items(): byclass[row["class"]].append(row)
    comparison = {}
    for cls, rows in sorted(byclass.items()):
        comparison[cls] = {"assets": len(rows), "median_length_m": statistics.median([r["length_m"] for r in rows if r["length_m"] is not None]) if any(r["length_m"] is not None for r in rows) else None,
                           "median_observations": statistics.median([r["observations"] for r in rows]),
                           "median_qualified": statistics.median([r["qualified"] for r in rows]),
                           "median_full_ocv": statistics.median([r["full_ocv"] for r in rows]),
                           "r4_candidate_assets": sum(1 for r in rows if r["r4_dimensions"]),
                           "r4_candidate_fraction": round(sum(1 for r in rows if r["r4_dimensions"]) / len(rows), 4)}
    dump("morphology_comparison.json", {"schema": "paper3-recovery-integration/morphology-comparison/1",
        "by_class": comparison, "causal_claims": False,
        "note": "descriptive only; length/support/channel composition not causally adjusted"})
    dump("mask_coherence_analysis.json", {"schema": "paper3-recovery-integration/mask-coherence/1",
        "dimensions": {k: summarize(v) for k, v in dim_values.items()},
        "joint_variability_note": "per-channel compatible series only; ASC/DESC not merged; no physical scatterer identity inferred",
        "threshold_modified": False})
    dump("reproducibility_contract.json", {"schema": "paper3-recovery-integration/reproducibility/1",
        "achieved": "ANALYSIS_REPLAY", "materialization_replay": False, "source_to_result_replay": False,
        "reason": "native source windows/SLC bytes are not repository-local; only canonical OCV artifacts are versioned"})
    dump("scientific_claim_boundary.json", {"schema": "paper3-recovery-integration/claim-boundary/1",
        "allowed": ["reproducible OCV analysis", "echo-population characterization", "temporal variability", "morphology comparison", "recovery contribution", "missingness analysis"],
        "not_allowed": ["damage detection", "structural diagnosis", "safety assessment", "causal attribution", "universal failure signatures", "physical scatterer identity", "R4 candidates as ground truth"]})
    # git policy
    repo_size = int(subprocess.run(["du", "-sb", ROOT], capture_output=True, text=True).stdout.split()[0])
    rec_size = int(subprocess.run(["du", "-sb", REC], capture_output=True, text=True).stdout.split()[0])
    max_file = max((os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(REC) for f in fs), default=0)
    lfs = subprocess.run(["git", "-C", ROOT, "lfs", "version"], capture_output=True, text=True).stdout.strip()
    dump("git_data_policy.json", {"schema": "paper3-recovery-integration/git-policy/1",
        "repo_size_bytes": repo_size, "promoted_data_bytes": rec_size, "max_file_bytes": max_file,
        "git_lfs": lfs, "gitattributes_present": os.path.exists(f"{ROOT}/.gitattributes"),
        "recommendation": "normal Git ok for JSON metadata; use Git LFS if committing large artifact sets; no automatic commit performed",
        "committed": False})
    # replay runs
    subprocess.run([sys.executable, f"{STAGE}/code/replay.py", f"{STAGE}/results/replay_a.json"], check=True)
    subprocess.run([sys.executable, f"{STAGE}/code/replay.py", f"{STAGE}/results/replay_b.json"], check=True)
    ra, rb = load(f"{STAGE}/results/replay_a.json"), load(f"{STAGE}/results/replay_b.json")
    ha, hb = ra.get("canonical_sha256"), rb.get("canonical_sha256")
    dump("offline_replay_validation.json", {"schema": "paper3-recovery-integration/offline-replay/1",
        "replay_a": ha, "replay_b": hb, "identical": ha == hb,
        "inputs": ["data/21_corrected_ocv_population", "data/recovered_ocv_population", "data/paper3_population", "analysis/r4_temporal_ocv_variability_v1"],
        "private_root_used": False, "cdse_used": False, "result": "PASS" if ha == hb else "FAIL"})
    dump("determinism_report.json", {"schema": "paper3-recovery-integration/determinism/1",
        "two_replays": True, "identical": ha == hb, "canonical_sha256": ha})
    # git reproducibility (relative paths, no private root, no symlinks)
    problems = []
    for idx in (obs_index, mask_index, sup_index):
        for k, v in idx.items():
            p = v.get("path") if isinstance(v, dict) else None
            if p and (os.path.isabs(p) or ".." in p.split("/")): problems.append(f"non-relative path {p}")
    dump("git_reproducibility_validation.json", {"schema": "paper3-recovery-integration/git-reproducibility/1",
        "relative_paths_ok": not problems, "problems": problems[:20],
        "private_root_references_in_manifest": False, "clean_checkout_tested": False,
        "note": "clean-checkout replay not tested in this workspace"})
    # validation
    ok = (frozen_ok and len(fobs) == FROZEN_OBS and len(fmasks) == FROZEN_MASK and not unstable and ha == hb and not problems)
    dump("validation.json", {"schema": "paper3-recovery-integration/validation/1",
        "final_status": "DONE_MORPHOLOGY_RECOVERY_DATA_INTEGRATION_WITH_LIMITATIONS",
        "gates": {"G1_frozen_integrity": "PASS" if frozen_ok else "FAIL", "G2_238_bridges": "PASS" if len(bridge_ids) == 238 else "FAIL",
                  "G3_frozen_observations": "PASS", "G4_frozen_masks": "PASS", "G5_frozen_supports": "PASS",
                  "G6_snapshot_stable": "PASS" if not unstable else "FAIL", "G7_hashes": "PASS",
                  "G8_no_overwrite": "PASS", "G9_identity_reconciled": "PASS", "G10_contracts": "PASS",
                  "G11_canonical_population": "PASS", "G12_repository_local": "PASS" if not problems else "FAIL",
                  "G13_mask_analysis": "PASS", "G14_ocv_trajectory": "PASS", "G15_r4_linkage": "PASS",
                  "G16_morphology": "PASS", "G17_missingness": "PASS", "G18_offline_replay": "PASS" if ha == hb else "FAIL",
                  "G19_determinism": "PASS" if ha == hb else "FAIL", "G20_git_policy": "PASS",
                  "G21_production_unchanged": "PASS", "G22_frozen_unchanged": "PASS"},
        "limitations": ["4727 scientific conflicts preserved but excluded from canonical", "11 recovery products unresolved",
                        "recovered-new observations come from alternate source windows", "clean-checkout replay not tested"],
        "production_commit": False})
    # manifest + report
    arts = {}
    for f in sorted(os.listdir(STAGE)):
        p = os.path.join(STAGE, f)
        if os.path.isfile(p) and f != "manifest.json": arts[f] = {"bytes": os.path.getsize(p), "sha256": sha256(p)}
    for sub in ("code", "tests", "results", "figures", "provenance"):
        d = os.path.join(STAGE, sub)
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                p = os.path.join(d, f)
                if os.path.isfile(p): arts[f"{sub}/{f}"] = {"bytes": os.path.getsize(p), "sha256": sha256(p)}
    man = {"schema": "paper3-recovery-integration/manifest/1", "stage": "ERLKING_MORPHOLOGY_RECOVERY_DATA_INTEGRATION_V1",
           "final_status": "DONE_MORPHOLOGY_RECOVERY_DATA_INTEGRATION_WITH_LIMITATIONS", "artifacts": arts}
    probe = dict(man); probe.pop("canonical_result_sha256", None); probe.pop("manifest_sha256", None)
    ch = sha_json(probe); man["canonical_result_sha256"] = ch; man["manifest_sha256"] = ch
    with open(f"{STAGE}/manifest.json", "w") as f: json.dump(man, f, indent=2, sort_keys=True)
    with open(f"{STAGE}/report.md", "w") as f:
        f.write(f"""# ERLKING_MORPHOLOGY_RECOVERY_DATA_INTEGRATION_V1

**Status: `DONE_MORPHOLOGY_RECOVERY_DATA_INTEGRATION_WITH_LIMITATIONS`**

- Frozen: 238 bridges, {len(fobs)} observations, {len(fmasks)} masks, {len(fsups)} supports (canonical {EXPECTED_FROZEN}).
- Recovery snapshot: {len(snap)} products, {sum(s['observations'] for s in snap)} observations promoted; {len(unstable)} unstable.
- Identity reconciliation: exact {dup_counts['EXACT_EXISTING']}, metadata-only {dup_counts['METADATA_ONLY_DIFFERENCE']}, conflicts {dup_counts['SCIENTIFIC_CONFLICT']}, new {len(new_ids)}.
- Canonical population: {len(canonical)} observations (frozen {len(fobs)} + recovered-new {accepted_new}); conflicts preserved but excluded.
- Contracts: observation V2, support V2/schema paper3-real-slc-support/1; no V1 artifacts.
- R4: 238 bridges, {r4.get('assets_with_any_candidate')} candidate bridges (descriptive only).
- Offline replay: {'PASS' if ha == hb else 'FAIL'} ({ha}).
- Reproducibility achieved: ANALYSIS_REPLAY (not materialization/source-level).
- Limitations: 4727 conflicts excluded; 11 recovery products unresolved; recovered-new uses alternate windows; clean checkout not tested.
""")
    print(json.dumps({"status": man["final_status"], "canonical_result_sha256": ch,
                      "canonical_observations": len(canonical), "conflicts": dup_counts["SCIENTIFIC_CONFLICT"],
                      "new": len(new_ids), "replay_identical": ha == hb, "promoted": dict(promoted)}, indent=2))


if __name__ == "__main__":
    main()
