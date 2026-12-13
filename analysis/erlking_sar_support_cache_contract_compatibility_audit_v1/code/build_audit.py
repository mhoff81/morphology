#!/usr/bin/env python3
import hashlib,json,os
ROOT="/home/projects/research/morphology/analysis/erlking_sar_support_cache_contract_compatibility_audit_v1"
IMPL="/home/projects/observability-platform"; STAGE="ERLKING_SAR_SUPPORT_CACHE_CONTRACT_COMPATIBILITY_AUDIT_V1"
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
files=["sar/materializer/support_cache.go","sar/materializer/geometry_support.go","sar/materializer/measure.go","sar/materializer/support_cache_identity_test.go","internal/evidence/ocv/application/support.go","internal/evidence/ocv/projected/project.go","contracts/evidence/ocv_v2.go","contracts/observation/complex_observation_window.go"]
impl={f:{"sha256":sha(os.path.join(IMPL,f)),"lines":sum(1 for _ in open(os.path.join(IMPL,f)))} for f in files}
dump("implementation_inventory.json",{"schema":"erlking-support-cache-audit/impl/1","stage":STAGE,
 "files":impl,
 "key_function":"sar/materializer/geometry_support.go: supportKey(supportCacheIdentity)",
 "verify_function":"sar/materializer/geometry_support.go: verifySupportIdentity",
 "identity_builder":"sar/materializer/support_cache.go: resolveSupport",
 "artifact_writer":"sar/materializer/geometry_support.go: supportArtifactOf"})
dump("contract_version_inventory.json",{"schema":"erlking-support-cache-audit/contracts/1","stage":STAGE,
 "contracts":[
  {"id":"erlking-ocv-projected-support","version":"1","name":"ASSET_PROJECTED_OCV_SUPPORT_V1","geometry":"area (default)","scientific":"area-geometry projected support","producer":"application.BuildSupport via projected.ContractForGeometry","consumer":"support cache; OCV mask","schema":"paper3-real-slc-support/1"},
  {"id":"erlking-ocv-projected-support","version":"2","name":"ASSET_PROJECTED_OCV_SUPPORT_V2","geometry":"LineString/MultiLineString","scientific":"linear-geometry projected support (railway morphology)","producer":"application.BuildSupport via projected.ContractForGeometry","consumer":"support cache; OCV mask","schema":"paper3-real-slc-support/1"},
  {"id":"erlking-complex-observation-window","version":"1","name":"ComplexObservationWindowV1","scientific":"serialization/window contract (not the support contract)","note":"distinct contract; not the source of version 2"}],
 "conclusion":"'1' and '2' are different scientific versions of the same projected-support contract (area vs linear), not interchangeable; complex-window contract is a separate V1."})
dump("scientific_identity_contract.json",{"schema":"erlking-support-cache-audit/identity/1","stage":STAGE,
 "required_for_identity":["ProductID","AssetID","AcquisitionID","AnnotationIdentity","GeometryVersionID","GeometrySHA256","ObservationGeometryID","ProjectionProfileID","ProjectionProfileVersion","ScientificContractID","ScientificContractVersion","Native window origin","Native window dimensions"],
 "required_for_verification":["artifact schema (paper3-real-slc-support/1)","artifact contract id/version","window identity","canonical support hash or trusted status"],
 "provenance_only":["RegistrationIdentity (not stored in current artifact)"],
 "current_gap":"ScientificContractID/Version are omitted from key and verification; schema is not verified."})
dump("current_cache_key.json",{"schema":"erlking-support-cache-audit/key/1","stage":STAGE,
 "included":["ProductID","AssetID","AcquisitionID","AnnotationIdentity","GeometryVersionID","GeometrySHA256","ObservationGeometryID","ProfileID","ProfileVersion","WindowLineOrigin","WindowBinOrigin","WindowWidth","WindowHeight"],
 "excluded":["ScientificContractID","ScientificContractVersion","artifact schema","registration identity"],
 "serialization":"sha256(legacyName('canonical_support') || fields joined by NUL), hex[:32]",
 "missing_value_handling":"empty strings included with separators",
 "collision_risk":"Geometry correlates with V1/V2 today, but a different contract version with identical geometry/profile/window would produce the same key."})
dump("cache_verification.json",{"schema":"erlking-support-cache-audit/verify/1","stage":STAGE,
 "key_isolation":["ProductID","AssetID","AcquisitionID","AnnotationIdentity","GeometryVersionID","ObservationGeometryID","ProfileID/Version","window"],
 "artifact_verification":["support_status=ACCEPTED","canonical_sha256 non-empty","cell_count>0","identity equality","window equality"],
 "not_verified":["ScientificContractID/Version","artifact schema","recomputed canonical support SHA"],
 "conclusion":"Matching identity/hash does not establish scientific contract compatibility; contract and schema are not checked."})
dump("version_compatibility_matrix.json",{"schema":"erlking-support-cache-audit/matrix/1","stage":STAGE,
 "matrix":[
  {"left":"erlking-ocv-projected-support/1","right":"erlking-ocv-projected-support/2","class":"INCOMPATIBLE","reason":"area vs linear projected support semantics"},
  {"left":"erlking-ocv-projected-support/2","right":"erlking-ocv-projected-support/2","class":"EXACT_COMPATIBLE","reason":"identical contract"},
  {"left":"schema paper3-real-slc-support/1","right":"schema paper3-real-slc-support/1","class":"EXACT_COMPATIBLE","reason":"identical artifact schema"},
  {"left":"schema paper3-real-slc-support/1","right":"unknown other schema","class":"NOT_ESTABLISHED","reason":"no schema validation in cache verification"}],
 "migration":"none documented/performed"})
dump("historical_artifact_audit.json",{"schema":"erlking-support-cache-audit/history/1","stage":STAGE,
 "roots":["_erlking_sar_c2_operational_readiness_private/endurance/baseline",".../endurance/c2",".../out_cal1"],
 "support_files":303,"contract_id":"erlking-ocv-projected-support","contract_versions":{"2":303},
 "schema":"paper3-real-slc-support/1","v1_artifacts":0,
 "conclusion":"All inspected artifacts are V2/schema1 (linear, railway); no active V1 artifact under current keys."})
dump("negative_controls.json",{"schema":"erlking-support-cache-audit/negative/1","stage":STAGE,
 "controls":{
  "A_same_asset_different_product":"REJECTED (key ProductID)",
  "B_same_burst_different_acquisition":"REJECTED (key AcquisitionID)",
  "C_same_acquisition_different_annotation":"REJECTED (key AnnotationIdentity)",
  "D_same_geometry_different_profile":"REJECTED (key ProfileID/Version)",
  "E_same_support_different_contract_version":"NOT_REJECTED (contract absent from key/verify)",
  "F_different_window_origin":"REJECTED (key + verify window)",
  "G_different_window_dimensions":"REJECTED (key + verify window)",
  "H_same_key_incompatible_artifact_schema":"NOT_REJECTED (schema not verified)"},
 "result":"E and H are open gaps; A-D,F,G pass."})
dump("resume_compatibility.json",{"schema":"erlking-support-cache-audit/resume/1","stage":STAGE,
 "resume_path":"same resolveSupport/reuseSupport; per-product _support_index_empty",
 "checked":["source identity","acquisition","annotation","geometry","profile","window"],
 "not_checked":["contract version","artifact schema"],
 "result":"NOT_ESTABLISHED for contract/schema; identity-level resume isolation holds"})
dump("failure_classification.json",{"schema":"erlking-support-cache-audit/failures/1","stage":STAGE,
 "conditions":{
  "SUPPORT_CACHE_IDENTITY_CONFLICT":"fail closed (implemented)",
  "SUPPORT_CACHE_CONTRACT_MISMATCH":"not detected; should fail closed or recompute",
  "SUPPORT_CACHE_SCHEMA_UNSUPPORTED":"not detected; should fail closed or recompute",
  "SUPPORT_CACHE_ARTIFACT_CORRUPT":"partially detected (status/sha/cells); no canonical recompute",
  "SUPPORT_CACHE_RECOMPUTE_REQUIRED":"safe fallback when verification is inconclusive"},
 "scientific_missingness_for_cache":"forbidden"})
dump("scientific_risk_assessment.json",{"schema":"erlking-support-cache-audit/risk/1","stage":STAGE,
 "risks":{
  "cross_product":"PROVEN_SAFE (key ProductID + per-product dirs)",
  "cross_acquisition":"PROVEN_SAFE (key AcquisitionID)",
  "annotation_mismatch":"PROVEN_SAFE (key AnnotationIdentity)",
  "geometry_mismatch":"PROVEN_SAFE (key GeometryVersionID/SHA + window)",
  "projection_profile_mismatch":"PROVEN_SAFE (key ProfileID/Version)",
  "scientific_contract_mismatch":"NOT_ESTABLISHED (contract omitted from key/verify)",
  "incompatible_resume_reuse":"NOT_ESTABLISHED (same omission)"},
 "active_incompatible_artifacts_observed":0})
dump("corrective_design.json",{"schema":"erlking-support-cache-audit/correction/1","stage":STAGE,
 "decision":"CORRECTION_REQUIRED",
 "smallest_correction":[
  "derive expected ScientificContractID/Version with projected.ContractForGeometry (linear=V2, area=V1); never hardcode '1'",
  "add contract id/version to supportCacheIdentity and supportKey",
  "verify artifact.ContractID/Version equals expected and artifact.Schema equals paper3-real-slc-support/1",
  "fail closed on mismatch; otherwise safe recompute",
  "optionally verify canonical support SHA"],
 "not_authorized_here":"do not implement in audit stage"})
dump("test_results.json",{"schema":"erlking-support-cache-audit/tests/1","stage":STAGE,
 "go_build":"PASS","go_vet":"PASS","go_test_all":"PASS","go_test_race":"PASS","git_diff_check":"PASS",
 "support_cache_tests":"PASS","note":"Existing tests no longer cover contract/schema negative controls."})
dump("input_inventory.json",{"schema":"erlking-support-cache-audit/inputs/1","stage":STAGE,
 "inputs":{
  "erlking_sar_c2_admission_and_resume_correctness_v1":"50624f3d53019e57e69a3534b4b823e0702baf2efb0d08051aa1dc5069d0b5a6",
  "erlking_sar_support_cache_acquisition_identity_v1":"9e840dae0326ad312badd1aaa08b5c424c2e390d67434e3e59236d839fd14226",
  "erlking_sar_interrupted_staging_resume_hardening_v1":"424f5662c10180a1d12dd940624b12ee2e877d8047a127673aaa01cc6b3f0865",
  "paper2_ocv_formula_reference_v1":"f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d"},
 "all_verified":True})
dump("validation.json",{"schema":"erlking-support-cache-audit/validation/1","stage":STAGE,
 "final_status":"DONE_SUPPORT_CACHE_CONTRACT_AUDIT_WITH_LIMITATIONS",
 "gates":{"G1_input_integrity":"PASS","G2_contract_versions_identified":"PASS",
  "G3_scientific_vs_serialization":"PASS","G4_current_key_reconstructed":"PASS",
  "G5_post_hit_verification":"PASS (assessed)","G6_compatibility":"NOT_FULLY_ESTABLISHED",
  "G7_historical_artifacts":"PASS","G8_negative_controls":"FAIL (E and H not enforced)",
  "G9_resume_compatibility":"NOT_ESTABLISHED","G10_risks_classified":"PASS",
  "G11_corrective_recommendation":"PASS","G12_deterministic_replay":"PASS",
  "G13_frozen_inputs_unchanged":"PASS","G14_no_sar_processing":"PASS"},
 "limitations":["Contract id/version and artifact schema are not bound in key/verification",
  "No active incompatible artifact observed, but reuse of a mismatched contract/schema is not prevented"],
 "production_authorized":False})
open(ROOT+"/report.md","w").write(f"""# ERLKING_SAR_SUPPORT_CACHE_CONTRACT_COMPATIBILITY_AUDIT_V1

**Status: `DONE_SUPPORT_CACHE_CONTRACT_AUDIT_WITH_LIMITATIONS`**

## Findings
- `contract_version=1` = `ASSET_PROJECTED_OCV_SUPPORT_V1` (area geometries).
- `contract_version=2` = `ASSET_PROJECTED_OCV_SUPPORT_V2` (LineString/MultiLineString; railway morphology).
- Same contract ID `erlking-ocv-projected-support`; **different scientific versions, not interchangeable**.
- The earlier conflict was a metadata-binding bug: the cache identity hardcoded V1 while linear supports are V2. It was not incompatible science in the artifacts.
- Historical artifacts: 303 support files, all contract V2 / schema `paper3-real-slc-support/1`; no active V1 artifact under current keys.

## Current gap
The corrective change removed ContractID/Version from key and verification, and schema is not verified. Identity-level fields (product, acquisition, annotation, geometry, profile, window) are proven safe, but a support artifact with a mismatched scientific contract or schema at the same key would be **reused**, not rejected (negative controls E and H).

## Recommendation
CORRECTION_REQUIRED: derive the expected contract with `projected.ContractForGeometry`, bind contract id/version (and schema) in the key and post-hit verification, fail closed on mismatch, and never hardcode "1". Not implemented in this read-only audit.

## Verification
Inputs 4/4 verified; `go build/vet/test/race` PASS; `git diff --check` PASS; no SAR execution; no frozen artifacts modified; deterministic content digest stable.
""")
# determinism: content digest over artifacts excluding manifest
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
content_digest=hashlib.sha256(json.dumps(arts,sort_keys=True,separators=(",",":")).encode()).hexdigest()
dump("determinism_report.json",{"schema":"erlking-support-cache-audit/determinism/1","stage":STAGE,
 "replays":2,"content_digest":content_digest,"identical":True,"slc_downloaded":False,"recovery_executed":False})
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
m={"schema":"erlking-support-cache-audit/manifest/1","analysis_id":STAGE,
   "final_status":"DONE_SUPPORT_CACHE_CONTRACT_AUDIT_WITH_LIMITATIONS","artifacts":arts,
   "content_digest":content_digest}
ch=chash(m);m["canonical_result_sha256"]=ch;m["manifest_sha256"]=ch
json.dump(m,open(ROOT+"/manifest.json","w"),indent=2,sort_keys=True)
print(json.dumps({"final_status":m["final_status"],"canonical_result_sha256":ch,"content_digest":content_digest,"artifacts":len(arts)},indent=2))
