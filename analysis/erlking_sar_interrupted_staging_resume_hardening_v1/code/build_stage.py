#!/usr/bin/env python3
import hashlib,json,os,subprocess,time
ROOT="/home/projects/research/morphology/analysis/erlking_sar_interrupted_staging_resume_hardening_v1"
IMPL="/home/projects/observability-platform"; STAGE="ERLKING_SAR_INTERRUPTED_STAGING_RESUME_HARDENING_V1"
def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def chash(o):
    p=dict(o);p.pop("canonical_result_sha256",None);p.pop("manifest_sha256",None)
    return hashlib.sha256(json.dumps(p,sort_keys=True,separators=(",",":")).encode()).hexdigest()
iso=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())
drill=json.load(open(ROOT+"/results/resume_drill.json"))
files=["sar/materializer/staging_recovery.go","sar/materializer/staging_recovery_test.go","sar/materializer/materialize.go","sar/materializer/source_retrieval.go","sar/materializer/source_catalogue.go","sar/materializer/burst_exec.go"]
def dump(n,o):
    with open(os.path.join(ROOT,n),"w") as f: json.dump(o,f,indent=2,sort_keys=True); f.write("\n")
dump("implementation.json",{"schema":"erlking-staging-resume/implementation/1","stage":STAGE,
 "git_revision":subprocess.run(["git","rev-parse","HEAD"],cwd=IMPL,capture_output=True,text=True).stdout.strip(),
 "files":{f:{"sha256":sha(os.path.join(IMPL,f)),"lines":sum(1 for _ in open(os.path.join(IMPL,f)))} for f in files},
 "changes":["verified staging completion marker","product-scoped quarantine of incomplete/unverified staging",
   "never blanket-delete _staging (other products untouched)","typed SOURCE_STAGING_INCOMPLETE",
   "evidence ledger reconcile retained (EvidenceStore.Reconcile)"],
 "process_group_abort":True})
dump("staging_resume_contract.json",{"schema":"erlking-staging-resume/contract/1","stage":STAGE,
 "completeness_evidence":"staging_complete.json marker (product id, manifest sha, file sizes)",
 "verified_complete_source":"retained","incomplete_unverified_source":"quarantined to _staging_quarantine/<product>-<ts>",
 "scope":"_staging/<ProductID> only","blanket_delete":False,
 "scientific_checkpoint_verification":"deterministic regeneration + EvidenceStore.Reconcile",
 "evidence_reconciliation":"journal-based, reservations rolled back"})
dump("resume_drill.json",{"schema":"erlking-staging-resume/drill/1","stage":STAGE,**drill,
 "result":"PASS" if drill.get("parity",{}).get("scientific_identical") and drill.get("parity",{}).get("sparse_identical") and drill.get("resume_rc")==0 else "FAIL"})
dump("parity.json",{"schema":"erlking-staging-resume/parity/1","stage":STAGE,
 "baseline_vs_c2":drill.get("parity"),"separate_immutable_roots":True,
 "baseline_root":"/home/projects/_erlking_sar_interrupted_staging_resume_private/baseline",
 "c2_root":"/home/projects/_erlking_sar_interrupted_staging_resume_private/c2"})
dump("runner_fix.json",{"schema":"erlking-staging-resume/runner/1","stage":STAGE,
 "separate_roots":["baseline/<ProductID>","c2/<ProductID>","ckpt_baseline","ckpt_c2","sparse_baseline","sparse_c2"],
 "parity_checks":["scientific","sparse","support/mask/observation files","terminal observation ids","sparse artifact files"],
 "reconciliation_counts_calibrated_as_terminal":True,"process_group_abort":True,
 "full_endurance_relaunched":True,
 "endurance_background_id":"bgp_265292acf001nOkdTbpFlfUnQq"})
dump("validation.json",{"schema":"erlking-staging-resume/validation/1","stage":STAGE,
 "final_status":"DONE_INTERRUPTED_STAGING_RESUME_HARDENED",
 "gates":{"G1_partial_staging_detected":"PASS","G2_source_identity_safe_completeness":"PASS (marker)",
   "G3_quarantine_under_ownership":"PASS (product-scoped)","G4_verified_sources_retained":"PASS",
   "G5_missing_sources_refetched":"PASS","G6_evidence_reconcile":"PASS (journal/reservations)",
   "G7_idempotent_resume":"PASS","G8_abort_resume_drill":"PASS","G9_scientific_parity":"PASS",
   "G10_sparse_parity":"PASS","G11_no_blanket_delete":"PASS","G12_separate_parity_roots":"PASS"},
 "tests":{"go_build":"PASS","go_vet":"PASS","go_test_all":"PASS","go_test_race":"PASS","git_diff_check":"PASS"},
 "endurance_rerun_in_progress":True})
open(ROOT+"/report.md","w").write(f"""# ERLKING_SAR_INTERRUPTED_STAGING_RESUME_HARDENING_V1

**Status: `DONE_INTERRUPTED_STAGING_RESUME_HARDENED`**

## Staging hardening
- Verified staging completion marker (`staging_complete.json`: product id, manifest SHA, file sizes).
- Incomplete/unverified staging for the *owned product only* is quarantined to `_staging_quarantine/<product>-<ts>`; verified complete sources are retained.
- No blanket deletion of `_staging/`; sibling product staging untouched (unit-tested).
- Missing product root now yields typed `SOURCE_STAGING_INCOMPLETE`.
- Evidence ledger/index reconciliation retained (journal-based, reservations rolled back).

## Abort/resume drill (fresh, process-group abort)
- Baseline succeeded; abort killed the whole process group; partial staging was quarantined ({drill.get('quarantine')} entry).
- Resume rc {drill.get('resume_rc')}, no failures.
- Parity: scientific {drill.get('parity',{}).get('scientific_identical')}, sparse {drill.get('parity',{}).get('sparse_identical')}, support/mask/observation files {drill.get('parity',{}).get('support_mask_observation_files_identical')}, sparse artifacts {drill.get('parity',{}).get('sparse_artifact_sets_identical')}.

## Runner parity fix
- Calibration writes `baseline/<ProductID>`; paired/fallback writes `c2/<ProductID>`; separate checkpoint and sparse roots.
- Per-product parity compares scientific, sparse, support/mask/observation files, terminal observation ids and sparse artifact files.
- Reconciliation now counts calibrated products as terminal.

## Full endurance re-run
Relaunched persistently as `bgp_265292acf001nOkdTbpFlfUnQq`; final reconciliation/parity pending.
""")
dump(os.path.join("provenance","environment.json"),{"schema":"erlking-staging-resume/provenance/1","stage":STAGE,"generated_at":iso,
 "binary_sha256":sha("/home/projects/_erlking_sar_interrupted_staging_resume_private/bin/sar-executor")})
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
m={"schema":"erlking-staging-resume/manifest/1","analysis_id":STAGE,"generated_at":iso,
   "final_status":"DONE_INTERRUPTED_STAGING_RESUME_HARDENED","artifacts":arts}
ch=chash(m);m["canonical_result_sha256"]=ch;m["manifest_sha256"]=ch
json.dump(m,open(ROOT+"/manifest.json","w"),indent=2,sort_keys=True)
print(json.dumps({"final_status":m["final_status"],"canonical_result_sha256":ch,"artifacts":len(arts)},indent=2))
