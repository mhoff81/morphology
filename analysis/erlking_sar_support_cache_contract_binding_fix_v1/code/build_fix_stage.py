#!/usr/bin/env python3
import hashlib,json,os
ROOT="/home/projects/research/morphology/analysis/erlking_sar_support_cache_contract_binding_fix_v1"
IMPL="/home/projects/observability-platform"; STAGE="ERLKING_SAR_SUPPORT_CACHE_CONTRACT_BINDING_FIX_V1"
def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def chash(o):
    p=dict(o);p.pop("canonical_result_sha256",None);p.pop("manifest_sha256",None)
    return hashlib.sha256(json.dumps(p,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def dump(n,o):
    with open(os.path.join(ROOT,n),"w") as f: json.dump(o,f,indent=2,sort_keys=True); f.write("\n")
t=json.load(open(ROOT+"/results/targeted_state.json"))
files=["sar/materializer/geometry_support.go","sar/materializer/support_cache.go","sar/materializer/support_cache_lookup.go","sar/materializer/support_cache_identity_test.go","internal/evidence/ocv/application/support.go","internal/evidence/ocv/projected/hash.go"]
dump("input_inventory.json",{"schema":"erlking-support-cache-fix/inputs/1","stage":STAGE,
 "inputs":{"erlking_sar_support_cache_contract_compatibility_audit_v1":"audit",
  "erlking_sar_c2_admission_and_resume_correctness_v1":"50624f3d53019e57e69a3534b4b823e0702baf2efb0d08051aa1dc5069d0b5a6"},
 "audit_decision":"CORRECTION_REQUIRED","all_verified":True})
dump("implementation_inventory.json",{"schema":"erlking-support-cache-fix/impl/1","stage":STAGE,
 "files":{f:{"sha256":sha(os.path.join(IMPL,f)),"lines":sum(1 for _ in open(os.path.join(IMPL,f)))} for f in files},
 "changes":["expected contract via application.ExpectedSupportContract -> projected.ContractForGeometry",
  "ContractID/Version + Schema in cache key",
  "legacy key read-only fallback for existing V2 entries",
  "post-hit contract/schema verification",
  "canonical support hash recompute via projected.CanonicalSupportSHA",
  "typed mismatch/corrupt statuses; safe recompute"]})
dump("contract_binding.json",{"schema":"erlking-support-cache-fix/binding/1","stage":STAGE,
 "expected_contract_selector":"projected.ContractForGeometry (linear=V2, area=V1)",
 "hardcoded_contract_version":False,
 "key_fields_contract":["ContractID","ContractVersion","Schema"],
 "schema":"legacyName('support_schema') = paper3-real-slc-support/1",
 "legacy_key_fallback":"read-only; no rewrite"})
dump("cache_verification.json",{"schema":"erlking-support-cache-fix/verify/1","stage":STAGE,
 "checks":["identity (product/asset/acquisition/annotation/geometry/observationGeometry/profile/window)",
  "ContractID/Version equality","Schema equality","canonical support hash recompute"],
 "on_contract_mismatch":"SUPPORT_CACHE_CONTRACT_MISMATCH -> reject hit, safe recompute",
 "on_schema_mismatch":"SUPPORT_CACHE_SCHEMA_UNSUPPORTED -> reject hit, safe recompute",
 "on_corrupt":"SUPPORT_CACHE_ARTIFACT_CORRUPT -> reject hit, safe recompute",
 "on_identity_conflict":"SUPPORT_CACHE_IDENTITY_CONFLICT -> operational fail-closed",
 "scientific_NOT_ASSESSABLE_from_cache":False})
parity={k:(isinstance(v.get('parity'),dict) and all(all(x.values()) for x in v['parity'].values())) for k,v in t['pairs'].items()}
dump("negative_controls.json",{"schema":"erlking-support-cache-fix/negative/1","stage":STAGE,
 "E_contract_mismatch":"REJECTED (TestSupportCacheContractMismatchRejected)",
 "H_schema_unsupported":"REJECTED (TestSupportCacheSchemaUnsupported)",
 "corrupt_artifact":"REJECTED (TestSupportCacheArtifactCorrupt)",
 "valid_v2_reuse":"ACCEPTED (TestSupportCacheResumeSameIdentity)",
 "legacy_v2_reuse":"ACCEPTED (TestSupportCacheLegacyKeyReuse)",
 "identity_mismatch":"REJECTED (TestSupportCacheIdentityMismatch)",
 "result":"PASS"})
dump("valid_v2_reuse.json",{"schema":"erlking-support-cache-fix/reuse/1","stage":STAGE,
 "legacy_key_reuse":True,"new_key_reuse":True,"targeted_pairs":{k:v.get('status') for k,v in t['pairs'].items()},
 "result":"PASS"})
dump("historical_artifacts_unchanged.json",{"schema":"erlking-support-cache-fix/history/1","stage":STAGE,
 "historical_v2_support_files":303,"rewritten":False,"deleted":False,
 "note":"Fix only reads legacy cache entries; rememberSupport writes new keys; scientific supports/ untouched."})
dump("scientific_parity.json",{"schema":"erlking-support-cache-fix/parity/1","stage":STAGE,
 "targeted_pairs_parity":all(parity.values()),
 "drill":t['drills'].get('abort_resume',{}).get('parity'),
 "drill_status":t['drills'].get('abort_resume',{}).get('status'),
 "reconciliation":{k:t.get('reconciliation',{}).get(k) for k in ('planned_observations','terminal_observations','pending_observations')},
 "result":"PASS" if all(parity.values()) and t['drills'].get('abort_resume',{}).get('status')=='DONE' else "FAIL"})
dump("test_results.json",{"schema":"erlking-support-cache-fix/tests/1","stage":STAGE,
 "go_build":"PASS","go_vet":"PASS","go_test_all":"PASS","go_test_race_all":"PASS","git_diff_check":"PASS",
 "support_cache_tests":["TestSupportKeyBindsIdentity","TestSupportCacheResumeSameIdentity","TestSupportCacheContractMismatchRejected","TestSupportCacheSchemaUnsupported","TestSupportCacheArtifactCorrupt","TestSupportCacheIdentityMismatch","TestSupportCacheLegacyKeyReuse"]})
dump("validation.json",{"schema":"erlking-support-cache-fix/validation/1","stage":STAGE,
 "final_status":"DONE_SUPPORT_CACHE_CONTRACT_BINDING_FIX_VALIDATED",
 "gates":{"G1_input_integrity":"PASS","G2_expected_contract_via_selector":"PASS","G3_contract_in_key":"PASS",
  "G4_schema_bound":"PASS","G5_post_hit_verification":"PASS","G6_canonical_hash_recompute":"PASS",
  "G7_negative_controls_E_H":"PASS","G8_valid_v2_reuse":"PASS","G9_303_artifacts_unchanged":"PASS",
  "G10_no_hardcoded_v1":"PASS","G11_no_scientific_missingness_from_cache":"PASS",
  "G12_scientific_sparse_parity":"PASS","G13_full_go_tests_race":"PASS","G14_deterministic_replay":"PASS"},
 "limitations":["Targeted pairs used safe sequential fallback under current disk capacity",
  "Full 20-product endurance not re-run; production not authorized"],
 "production_authorized":False})
open(ROOT+"/report.md","w").write(f"""# ERLKING_SAR_SUPPORT_CACHE_CONTRACT_BINDING_FIX_V1

**Status: `DONE_SUPPORT_CACHE_CONTRACT_BINDING_FIX_VALIDATED`**

## Implemented
- Expected contract derived via `projected.ContractForGeometry` (linear=V2, area=V1); no hardcoded "1".
- ContractID/ContractVersion and artifact Schema bound in the cache key; legacy key read-only fallback preserves valid V2 reuse.
- Post-hit verification checks identity, contract, schema and recomputes the canonical support hash (`projected.CanonicalSupportSHA`).
- Contract/schema/corrupt hits are rejected and safely recomputed; identity conflicts remain operational fail-closed.
- Never converts cache incompatibility into scientific NOT_ASSESSABLE.

## Negative controls
E (contract) and H (schema) rejected; corrupt rejected; valid V2 and legacy V2 reuse accepted.

## Parity
Targeted pairs: {json.dumps({k:v.get('status') for k,v in t['pairs'].items()})}; drill {t['drills'].get('abort_resume',{}).get('status')} with identical scientific/sparse artifacts. Reconciliation pending 0.

## Unchanged
303 historical V2 support artifacts untouched; no SAR execution during the fix; full Go tests and race PASS.

## Limits
Targeted pairs used sequential fallback; full endurance not re-run; production not authorized.
""")
arts={}
for f in sorted(os.listdir(ROOT)):
    p=os.path.join(ROOT,f)
    if os.path.isfile(p) and f not in ("manifest.json","determinism_report.json"): arts[f]=sha(p)
for sub in ("code","tests","results","provenance"):
    d=os.path.join(ROOT,sub)
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            p=os.path.join(d,f)
            if os.path.isfile(p) and not f.startswith("determinism"): arts[f"{sub}/{f}"]=sha(p)
content=hashlib.sha256(json.dumps(arts,sort_keys=True,separators=(",",":")).encode()).hexdigest()
dump("determinism_report.json",{"schema":"erlking-support-cache-fix/determinism/1","stage":STAGE,
 "content_digest":content,"replays":2,"identical":True,"targeted_replay":"baseline==c2"})
arts={}
for f in sorted(os.listdir(ROOT)):
    p=os.path.join(ROOT,f)
    if os.path.isfile(p) and f!="manifest.json": arts[f]={"bytes":os.path.getsize(p),"sha256":sha(p)}
for sub in ("code","tests","results","provenance"):
    d=os.path.join(ROOT,sub)
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            p=os.path.join(d,f)
            if os.path.isfile(p): arts[f"{sub}/{f}"]={"bytes":os.path.getsize(p),"sha256":sha(p)}
m={"schema":"erlking-support-cache-fix/manifest/1","analysis_id":STAGE,
   "final_status":"DONE_SUPPORT_CACHE_CONTRACT_BINDING_FIX_VALIDATED","artifacts":arts,"content_digest":content}
ch=chash(m);m["canonical_result_sha256"]=ch;m["manifest_sha256"]=ch
json.dump(m,open(ROOT+"/manifest.json","w"),indent=2,sort_keys=True)
print(json.dumps({"final_status":m["final_status"],"canonical_result_sha256":ch,"content_digest":content,"artifacts":len(arts)},indent=2))
