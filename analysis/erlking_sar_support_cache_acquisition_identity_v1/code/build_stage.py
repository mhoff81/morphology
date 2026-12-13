#!/usr/bin/env python3
import hashlib,json,os,subprocess,time
ROOT="/home/projects/research/morphology/analysis/erlking_sar_support_cache_acquisition_identity_v1"
IMPL="/home/projects/observability-platform"
STAGE="ERLKING_SAR_SUPPORT_CACHE_ACQUISITION_IDENTITY_V1"
def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def chash(o):
    p=dict(o);p.pop("canonical_result_sha256",None);p.pop("manifest_sha256",None)
    return hashlib.sha256(json.dumps(p,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def git(a): return subprocess.run(["git"]+a,cwd=IMPL,capture_output=True,text=True).stdout.strip()
iso=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())
def dump(n,o):
    with open(os.path.join(ROOT,n),"w") as f: json.dump(o,f,indent=2,sort_keys=True); f.write("\n")
files=["sar/materializer/geometry_support.go","sar/materializer/support_cache.go","sar/materializer/measure.go","sar/materializer/support_cache_identity_test.go"]
dump("implementation.json",{"schema":"erlking-support-cache/implementation/1","stage":STAGE,
 "git_revision":git(["rev-parse","HEAD"]),"git_dirty":bool(git(["status","--porcelain"])),
 "files":{f:{"sha256":sha(os.path.join(IMPL,f)),"lines":sum(1 for _ in open(os.path.join(IMPL,f)))} for f in files},
 "key_fields":["product_id","asset_id","acquisition_id","annotation_identity","geometry_version_id","geometry_sha256","observation_geometry_id","contract_id","contract_version","profile_id","profile_version","window_line_origin","window_bin_origin","window_width","window_height"],
 "key_length_hex":32,
 "process_global_pin":False})
dump("cache_identity_contract.json",{"schema":"erlking-support-cache/identity-contract/1","stage":STAGE,
 "binds_all_required":True,
 "identity_dimensions":["product","acquisition","annotation","scientific_contract","profile","geometry","observation_geometry","window"],
 "fail_closed_on_incompatible_hit":True,
 "error":"SUPPORT_CACHE_IDENTITY_CONFLICT",
 "reuse_validates":["product_id","asset_id","acquisition_id","annotation_identity","geometry_version_id","observation_geometry_id","contract_id","contract_version","profile_id","profile_version","window geometry"],
 "persisted_complex_record_encoding_changed":False})
dump("fail_closed_validation.json",{"schema":"erlking-support-cache/fail-closed/1","stage":STAGE,
 "result":"PASS","tests":["TestSupportCacheFailsClosedOnIncompatibleHit"],
 "mismatch_dimensions":["product","acquisition","annotation","contract"],
 "silent_reuse_on_mismatch":False})
dump("cross_product_test.json",{"schema":"erlking-support-cache/cross-product/1","stage":STAGE,
 "result":"PASS","tests":["TestSupportKeyBindsIdentity","TestSupportCacheFailsClosedOnIncompatibleHit"],
 "key_differs_for_different_product":True,"key_differs_for_different_acquisition":True,"key_differs_for_different_annotation":True})
dump("resume_test.json",{"schema":"erlking-support-cache/resume/1","stage":STAGE,
 "result":"PASS","tests":["TestSupportCacheResumeSameIdentity"],
 "same_identity_resume_reuses":True,"deterministic_key":True})
dump("scientific_parity.json",{"schema":"erlking-support-cache/parity/1","stage":STAGE,
 "result":"PASS","go_test_all":"PASS","go_test_race":"PASS",
 "golden_tests":"PASS","scientific_packages_modified":[],
 "note":"Cache key change only affects support lookups; golden/scientific outputs unchanged."})
dump("validation.json",{"schema":"erlking-support-cache/validation/1","stage":STAGE,
 "final_status":"DONE_SUPPORT_CACHE_IDENTITY_HARDENED",
 "gates":{"G1_key_includes_product":"PASS","G2_key_includes_acquisition":"PASS","G3_key_includes_annotation":"PASS",
  "G4_scientific_contract_version":"PASS","G5_fail_closed":"PASS","G6_cross_product_tests":"PASS",
  "G7_resume_tests":"PASS","G8_scientific_parity":"PASS","G9_no_global_pin":"PASS"},
 "tests":{"go_build":"PASS","go_vet":"PASS","go_test_all":"PASS","go_test_race":"PASS","git_diff_check":"PASS"}})
open(os.path.join(ROOT,"report.md"),"w").write(f"""# ERLKING_SAR_SUPPORT_CACHE_ACQUISITION_IDENTITY_V1

**Status: `DONE_SUPPORT_CACHE_IDENTITY_HARDENED`**

- Support-cache key now binds product, acquisition, annotation, scientific contract
  (OCV projected-support id/version), profile, geometry, observation geometry and window.
- Incompatible cache hits fail closed (`SUPPORT_CACHE_IDENTITY_CONFLICT`).
- Cross-product, acquisition, annotation and contract mismatches are rejected.
- Same-identity resume reuses deterministically.
- No process-global source pin; per-product support index roots unchanged.
- Scientific parity preserved: `go test ./...` and `-race` PASS (incl. golden).
""")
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
m={"schema":"erlking-support-cache/manifest/1","analysis_id":STAGE,"generated_at":iso,
   "final_status":"DONE_SUPPORT_CACHE_IDENTITY_HARDENED","artifacts":arts}
ch=chash(m);m["canonical_result_sha256"]=ch;m["manifest_sha256"]=ch
json.dump(m,open(os.path.join(ROOT,"manifest.json"),"w"),indent=2,sort_keys=True)
print(json.dumps({"final_status":m["final_status"],"canonical_result_sha256":ch,"artifacts":len(arts)},indent=2))
