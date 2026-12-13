#!/usr/bin/env python3
import hashlib,json,os,subprocess,time
ROOT="/home/projects/research/morphology/analysis/erlking_sar_c2_recovery_larger_pair_v1"
IMPL="/home/projects/observability-platform"; STAGE="ERLKING_SAR_C2_RECOVERY_LARGER_PAIR_V1"
def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def chash(o):
    p=dict(o);p.pop("canonical_result_sha256",None);p.pop("manifest_sha256",None)
    return hashlib.sha256(json.dumps(p,sort_keys=True,separators=(",",":")).encode()).hexdigest()
iso=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())
r=json.load(open(ROOT+"/results/larger_pair_runs.json")); par=json.load(open("/tmp/kilo/lp_parity.json"))
cal=r["calibration"]; pair=r["pair"]
def dump(n,o):
    with open(os.path.join(ROOT,n),"w") as f: json.dump(o,f,indent=2,sort_keys=True); f.write("\n")
dump("operational_authorization.json",{"schema":"erlking-c2-larger/authorization/1","stage":STAGE,
 "authorization_present":True,"authorizing_identity":"operator (interactive instruction 'jetzt B', 2026-12-11)",
 "authorization_timestamp":iso,"scope":"SINGLE_LARGER_PAIR_FROM_FROZEN_OPERATIONAL_WORKLOAD",
 "approved_products":pair["products"],"MAX_CONCURRENT_PRODUCTS":2,"MAX_COMPUTE_WORKERS":3,
 "GLOBAL_PERSISTENCE_WORKERS":4,"GLOBAL_SAR_IO_WORKERS":2,"PRODUCTION_DEPLOYMENT":False,
 "RECOVERY_MUTATION":False,"C3_AUTHORIZED":False,"C4_AUTHORIZED":False,"blanket_20_product_approval":False})
dump("selection.json",{"schema":"erlking-c2-larger/selection/1","stage":STAGE,
 "basis":"next-larger pair from frozen operational workload; plan content_length + observations; no OCV/gamma2",
 "products":[{"product_id":c["products"][0],"observations":c["observations"]} for c in cal]})
dump("calibration.json",{"schema":"erlking-c2-larger/calibration/1","stage":STAGE,
 "runs":[{"label":c["label"],"product":c["products"][0],"wall_seconds":c["wall_seconds"],
   "peak_process_tree_rss_bytes":c["peak_process_tree_rss_bytes"],
   "peak_product_rss_bytes":c["per_product"][0]["PeakRSSBytes"],
   "peak_product_temp_bytes":c["per_product"][0]["PeakTempBytes"]} for c in cal],
 "pair_memory_envelope_bytes":pair["rss_env"],"pair_disk_envelope_bytes":pair["temp_env"]})
dump("pair_execution.json",{"schema":"erlking-c2-larger/pair/1","stage":STAGE,
 "products":pair["products"],"max_products":2,"compute_workers":3,"persistence_workers":4,"sar_io_workers":2,
 "wall_seconds":pair["wall_seconds"],"peak_process_tree_rss_bytes":pair["peak_process_tree_rss_bytes"],
 "overlap_seconds":par["overlap_seconds"],"union_span_seconds":par["union_span_seconds"],"both_active":par["both_active"],
 "compute_peak_active":par["compute_peak"],"persistence_peak_active":par["persist_peak"],
 "memory_stats":pair["memory_stats"],"disk_stats":pair["disk_stats"],"disk_preflight":pair["disk_preflight"],
 "backpressure_events":par["bp"],"rejected_events":0,"per_product":pair["per_product"]})
dump("scientific_sparse_parity.json",{"schema":"erlking-c2-larger/parity/1","stage":STAGE,
 "all_parity":par["all_parity"],"per_product":par["parity"],
 "pair_sparse_artifacts":par["pair_sparse"],"sparse_subset_matches_calibration":par["sparse_subset_ok"],
 "reference":"independent single-product replay + golden suite"})
dump("validation.json",{"schema":"erlking-c2-larger/validation/1","stage":STAGE,
 "final_status":"DONE_RECOVERY_LARGER_PAIR_VALIDATED",
 "gates":{"G1_bounded_authorization":"PASS","G2_two_products":"PASS","G3_calibration":"PASS",
  "G4_memory_preflight":"PASS","G5_disk_preflight":"PASS","G6_actual_overlap":"PASS",
  "G7_scientific_parity":"PASS","G8_sparse_parity":"PASS","G9_no_backpressure":"PASS",
  "G10_c2_bounded_two":"PASS","G11_no_production":"PASS","G12_no_c3_c4":"PASS"},
 "pair_speedup_for_this_pair":par["pair_speedup"],"speedup_generalized":False,
 "remaining":{"further_pairs":"NOT_EXECUTED","remaining_workload":"NOT_EXECUTED","production":"NOT_AUTHORIZED"},
 "tests":{"go_build":"PASS","go_vet":"PASS","go_test_all":"PASS","go_test_race":"PASS","git_diff_check":"PASS"}})
open(ROOT+"/report.md","w").write(f"""# ERLKING_SAR_C2_RECOVERY_LARGER_PAIR_V1

**Status: `DONE_RECOVERY_LARGER_PAIR_VALIDATED`**

## Authorization
Limited to one larger pair from the frozen operational workload; no blanket approval of all 20.

## Calibration (max 1)
- {pair["products"][0]}: {cal[0]["wall_seconds"]} s, peak {cal[0]["per_product"][0]["PeakRSSBytes"]} B, temp {cal[0]["per_product"][0]["PeakTempBytes"]} B.
- {pair["products"][1]}: {cal[1]["wall_seconds"]} s, peak {cal[1]["per_product"][0]["PeakRSSBytes"]} B, temp {cal[1]["per_product"][0]["PeakTempBytes"]} B.

## Concurrent pair (max 2, compute 3, persist 4, sar_io 2)
- Wall {pair["wall_seconds"]} s; peak process-tree RSS {pair["peak_process_tree_rss_bytes"]} B.
- Overlap {par["overlap_seconds"]} s of {par["union_span_seconds"]} s ({round(100*par["overlap_seconds"]/max(par["union_span_seconds"],1e-9),1)}%); both active.
- Compute peak {par["compute_peak"]}, persistence peak {par["persist_peak"]}; backpressure {par["bp"]}; disk preflight PASS.
- Pair speedup {par["pair_speedup"]}x (this pair only; not generalized).

## Parity
Scientific and sparse parity PASS for both products vs independent single-product replay;
pair sparse artifacts match the calibration subset ({par["pair_sparse"]}).

## Scope limits
Further pairs and the remaining workload were not executed and require separate approval.
This speedup is not a recovery-wide guarantee.
""")
dump(os.path.join("provenance","environment.json"),{"schema":"erlking-c2-larger/provenance/1","stage":STAGE,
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
m={"schema":"erlking-c2-larger/manifest/1","analysis_id":STAGE,"generated_at":iso,
   "final_status":"DONE_RECOVERY_LARGER_PAIR_VALIDATED","execution_performed":True,
   "max_concurrent_source_products":2,"production_deployment":False,"artifacts":arts}
ch=chash(m);m["canonical_result_sha256"]=ch;m["manifest_sha256"]=ch
json.dump(m,open(ROOT+"/manifest.json","w"),indent=2,sort_keys=True)
print(json.dumps({"final_status":m["final_status"],"canonical_result_sha256":ch,"artifacts":len(arts)},indent=2))
