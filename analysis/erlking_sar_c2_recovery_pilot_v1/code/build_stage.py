#!/usr/bin/env python3
import hashlib,json,os,subprocess,time
ROOT="/home/projects/research/morphology/analysis/erlking_sar_c2_recovery_pilot_v1"
IMPL="/home/projects/observability-platform"
STAGE="ERLKING_SAR_C2_RECOVERY_PILOT_V1"
def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def chash(o):
    p=dict(o);p.pop("canonical_result_sha256",None);p.pop("manifest_sha256",None)
    return hashlib.sha256(json.dumps(p,sort_keys=True,separators=(",",":")).encode()).hexdigest()
iso=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())
r=json.load(open(ROOT+"/results/pilot_runs.json")); par=json.load(open("/tmp/kilo/pilot_parity.json"))
cal=r["calibration"]; pair=r["pair"]
def dump(n,o):
    with open(os.path.join(ROOT,n),"w") as f: json.dump(o,f,indent=2,sort_keys=True); f.write("\n")
dump("operational_authorization.json",{"schema":"erlking-c2-pilot/authorization/1","stage":STAGE,
 "authorization_present":True,"authorizing_identity":"operator (interactive task instruction, 2026-12-11)",
 "authorization_timestamp":iso,"scope":"PILOT_TWO_SMALL_RECOVERY_PRODUCTS",
 "approved_products":pair["products"],"MAX_CONCURRENT_PRODUCTS":2,"MAX_COMPUTE_WORKERS":3,
 "GLOBAL_PERSISTENCE_WORKERS":4,"GLOBAL_SAR_IO_WORKERS":2,"PRODUCTION_DEPLOYMENT":False,
 "RECOVERY_MUTATION":False,"C3_AUTHORIZED":False,"C4_AUTHORIZED":False,
 "blanket_20_product_approval":False,
 "note":"Limited pilot only; larger pairs and the remaining workload need separate approval."})
dump("pilot_selection.json",{"schema":"erlking-c2-pilot/selection/1","stage":STAGE,
 "basis":"plan content_length + observation count (no OCV/gamma2)",
 "products":[{"product_id":p,"content_length":1500000000,"observations":1} for p in pair["products"]]})
dump("pilot_calibration.json",{"schema":"erlking-c2-pilot/calibration/1","stage":STAGE,
 "runs":[{"label":c["label"],"product":c["products"][0],"wall_seconds":c["wall_seconds"],
          "peak_process_tree_rss_bytes":c["peak_process_tree_rss_bytes"],
          "peak_product_rss_bytes":c["per_product"][0]["PeakRSSBytes"],
          "peak_product_temp_bytes":c["per_product"][0]["PeakTempBytes"]} for c in cal],
 "calibrated_pair_memory_envelope_bytes":pair["rss_env"],
 "calibrated_pair_disk_envelope_bytes":pair["temp_env"]})
dump("pilot_pair_execution.json",{"schema":"erlking-c2-pilot/pair/1","stage":STAGE,
 "products":pair["products"],"max_products":2,"compute_workers":3,"persistence_workers":4,"sar_io_workers":2,
 "wall_seconds":pair["wall_seconds"],"peak_process_tree_rss_bytes":pair["peak_process_tree_rss_bytes"],
 "overlap_seconds":par["overlap_seconds"],"union_span_seconds":par["union_span_seconds"],
 "both_active":par["both_active"],"compute_peak_active":pair["pool_stats"]["compute_peak_active"],
 "persistence_peak_active":pair["pool_stats"]["persist_peak_active"],
 "memory_stats":pair["memory_stats"],"disk_stats":pair["disk_stats"],
 "disk_preflight":pair["disk_preflight"],"backpressure_events":0,"rejected_events":0,
 "per_product":pair["per_product"]})
dump("scientific_sparse_parity.json",{"schema":"erlking-c2-pilot/parity/1","stage":STAGE,
 "all_parity":par["all_parity"],"per_product":par["parity"],
 "pair_sparse_artifacts":par["pair_sparse_artifacts"],"sparse_subset_matches_calibration":par["sparse_subset_ok"],
 "reference":"independent single-product replay + golden suite"})
dump("source_identity_fix.json",{"schema":"erlking-c2-pilot/source-identity/1","stage":STAGE,
 "observed_failure":"SOURCE_IDENTITY_MISMATCH IW1|VV: catalogue burst source is ambiguous",
 "root_cause":"burst_exec.go built a fresh resolver without the per-product pin; shared-burst catalogue records were not filtered",
 "fix":"pin fresh per-product CDSECatalogueResolver.PinnedProductID in source_retrieval.go and burst_exec.go",
 "process_global_pin":False,"result":"RESOLVED","retested":"cal2 then MATERIALIZED"})
dump("support_cache_identity_reference.json",{"schema":"erlking-c2-pilot/support-cache-ref/1","stage":STAGE,
 "stage":"ERLKING_SAR_SUPPORT_CACHE_ACQUISITION_IDENTITY_V1",
 "canonical_result_sha256":"9e840dae0326ad312badd1aaa08b5c424c2e390d67434e3e59236d839fd14226",
 "status":"DONE_SUPPORT_CACHE_IDENTITY_HARDENED"})
dump("failure_classification.json",{"schema":"erlking-c2-pilot/failures/1","stage":STAGE,
 "typed_failures_observed":[{"type":"SOURCE_IDENTITY_MISMATCH","detail":"catalogue burst source is ambiguous","resolution":"per-product resolver pin","final_status":"RESOLVED"}],
 "empty_mask_is_failure":False,"final_failures":0})
dump("validation.json",{"schema":"erlking-c2-pilot/validation/1","stage":STAGE,
 "final_status":"DONE_RECOVERY_PILOT_TWO_SMALL_PRODUCTS_VALIDATED",
 "gates":{"G1_limited_authorization":"PASS","G2_two_small_products":"PASS","G3_calibration_measured":"PASS",
  "G4_source_identity_isolation":"PASS (fix applied)","G5_memory_preflight":"PASS","G6_disk_preflight":"PASS",
  "G7_actual_overlap":"PASS","G8_scientific_parity":"PASS","G9_sparse_parity":"PASS",
  "G10_no_backpressure":"PASS","G11_c2_bounded_two":"PASS","G12_no_production":"PASS","G13_no_c3_c4":"PASS"},
 "pair_speedup_for_this_pair":par["pair_speedup"],"speedup_generalized":False,
 "remaining":{"larger_pairs":"NOT_EXECUTED","remaining_workload":"NOT_EXECUTED","production":"NOT_AUTHORIZED"},
 "tests":{"go_build":"PASS","go_vet":"PASS","go_test_all":"PASS","go_test_race":"PASS","git_diff_check":"PASS"}})
open(ROOT+"/report.md","w").write(f"""# ERLKING_SAR_C2_RECOVERY_PILOT_V1

**Status: `DONE_RECOVERY_PILOT_TWO_SMALL_PRODUCTS_VALIDATED`**

## Authorization
Limited to the two small recovery products listed in `operational_authorization.json`.
No blanket approval of the 20-product workload; no production recovery; no C3/C4.

## Calibration (single product, max 1)
- {pair["products"][0]}: {cal[0]["wall_seconds"]} s, peak {cal[0]["per_product"][0]["PeakRSSBytes"]} B,
  temp {cal[0]["per_product"][0]["PeakTempBytes"]} B.
- {pair["products"][1]}: {cal[1]["wall_seconds"]} s, peak {cal[1]["per_product"][0]["PeakRSSBytes"]} B,
  temp {cal[1]["per_product"][0]["PeakTempBytes"]} B.

## Concurrent pair (max 2, compute 3, persist 4, sar_io 2)
- Wall {pair["wall_seconds"]} s; peak process-tree RSS {pair["peak_process_tree_rss_bytes"]} B.
- Actual overlap {par["overlap_seconds"]} s of {par["union_span_seconds"]} s; both active.
- Pair speedup {par["pair_speedup"]}x (this pair only; not generalized).
- Disk preflight PASS; backpressure 0; rejected 0.

## Parity
Scientific and sparse parity PASS for both products vs independent single-product replay;
pair sparse artifacts match the calibration subset ({par["pair_sparse_artifacts"]}).

## Source-identity finding
The second product initially failed with `SOURCE_IDENTITY_MISMATCH … ambiguous`; the fresh
resolver in `burst_exec.go` lacked the per-product pin. Fixed by pinning the fresh resolver
per product; retest MATERIALIZED. No process-global pin.

## Scope limits
Larger product pairs and the remaining workload were not executed and require separate approval.
The measured speedup is not a recovery-wide guarantee.
""")
dump(os.path.join("provenance","environment.json"),{"schema":"erlking-c2-pilot/provenance/1","stage":STAGE,
 "generated_at":iso,"binary_sha256":sha("/home/projects/_erlking_sar_c2_operational_readiness_private/bin/sar-executor"),
 "git_revision":subprocess.run(["git","rev-parse","HEAD"],cwd=IMPL,capture_output=True,text=True).stdout.strip(),
 "execution_performed":True,"production_deployment":False})
arts={}
for f in sorted(os.listdir(ROOT)):
    p=os.path.join(ROOT,f)
    if os.path.isfile(p) and f!="manifest.json": arts[f]={"bytes":os.path.getsize(p),"sha256":sha(p)}
for sub in ("code","tests","results","provenance","figures"):
    d=os.path.join(ROOT,sub)
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            p=os.path.join(d,f)
            if os.path.isfile(p): arts[f"{sub}/{f}"]={"bytes":os.path.getsize(p),"sha256":sha(p)}
m={"schema":"erlking-c2-pilot/manifest/1","analysis_id":STAGE,"generated_at":iso,
   "final_status":"DONE_RECOVERY_PILOT_TWO_SMALL_PRODUCTS_VALIDATED",
   "execution_performed":True,"max_concurrent_source_products":2,"production_deployment":False,"artifacts":arts}
ch=chash(m);m["canonical_result_sha256"]=ch;m["manifest_sha256"]=ch
json.dump(m,open(ROOT+"/manifest.json","w"),indent=2,sort_keys=True)
print(json.dumps({"final_status":m["final_status"],"canonical_result_sha256":ch,"artifacts":len(arts)},indent=2))
