#!/usr/bin/env python3
import json,os,subprocess,time,hashlib,glob,sys,signal
S="/home/projects/research/morphology/analysis/erlking_sar_interrupted_staging_resume_hardening_v1"
PRIV="/home/projects/_erlking_sar_interrupted_staging_resume_private"
BIN=PRIV+"/bin/sar-executor"; PROFILE=S+"/code/run_profile_tree.py"
SIDECAR="/home/projects/observability-platform/sar/materializer/sparse_artifact_producer.py"
RES=S+"/results"; PLANROOT="/home/projects/research/morphology/data/21_corrected_ocv_population/work/plans"
PID="4922e1a8-c250-402b-b42a-5275ec3bff12"; ENV_RSS=5905580032; ENV_TEMP=5637144576
def build(execid,out,ckpt):
    plan=json.load(open(f"{PLANROOT}/{PID}.json")); src=[{"product_id":PID,"plan_path":f"{PLANROOT}/{PID}.json","acquisition_id":""}]
    jobs=[];sel=set();i=0
    for b in plan.get("bursts",[]):
        for o in b.get("observations",[]):
            i+=1; jobs.append({"observation_id":f"{PID}:{i}","product_id":PID,"asset_id":o["asset_id"],"acquisition_id":o["acquisition_id"],"observation_geometry_id":o["observation_geometry_id"],"scientific_contract_version":"OCV_V2"})
            sel.add("|".join([o["asset_id"],o["acquisition_id"],o["observation_geometry_id"]]))
    return {"schema":"erlking-sar-execution-manifest/1","execution_id":execid,"manifest_version":"1","source_products":src,"observation_jobs":jobs,"scientific_contracts":{"OCV":"OCV_V2"},
      "resource_limits":{"max_concurrent_source_products":1,"global_sar_io_workers":1,"global_ocv_compute_workers":3,"global_persistence_workers":4,"queue_capacity":32},
      "output_root":out,"checkpoint_root":ckpt,"evidence_policy":{"mode":"BEST_EFFORT","max_durable_evidence_bytes":2000000000},"source_provenance":"resume drill"},sorted(sel)
def run(label,out,ckpt,sparse,interrupt=None):
    m,sel=build(f"exec:resume:{label}",out,ckpt)
    mp=f"{PRIV}/manifest_{label}.json"; sp=f"{PRIV}/selection_{label}.json"
    json.dump(m,open(mp,"w")); json.dump(sel,open(sp,"w"))
    ram=int(open("/proc/meminfo").read().split("MemAvailable:")[1].split()[0])*1024
    sv=os.statvfs("/home/projects"); disk=sv.f_bavail*sv.f_frsize
    cmd=["python3",PROFILE,"--output",f"{RES}/{label}_run.json","--stdout",f"{RES}/{label}_stdout.log","--stderr",f"{RES}/{label}_stderr.log","--env-file","/home/projects/erlking_mvp/.env","--sample-seconds","0.2","--",BIN,"--manifest",mp,"--sparse-enabled","--sparse-root",sparse,"--sparse-sidecar",SIDECAR,"--sparse-selection",sp,"--available-ram",str(ram),"--free-disk",str(disk),"--envelope-rss",str(ENV_RSS),"--envelope-temp",str(ENV_TEMP)]
    if interrupt:
        p=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        time.sleep(interrupt)
        try: os.killpg(os.getpgid(p.pid),signal.SIGKILL)
        except ProcessLookupError: pass
        p.wait(); time.sleep(2)
        return {"label":label,"interrupted":True}
    subprocess.run(cmd,capture_output=True,text=True)
    rj=json.load(open(f"{RES}/{label}_run.json")); raw=open(f"{RES}/{label}_stdout.log").read().strip(); o=json.loads(raw) if raw else {}
    return {"label":label,"returncode":rj["returncode"],"wall":rj["wall_seconds"],"peak_rss":rj["peak_process_tree_rss_bytes"],"products":o.get("result",{}).get("Products",[]),"failures":o.get("result",{}).get("Failures",{}),"stderr":open(f"{RES}/{label}_stderr.log").read().strip()}
def sci(d):
    d=json.loads(json.dumps(d)); d.pop("source",None); d.pop("database",None); d.pop("permanent",None); d.get("temporary",{}).pop("complex_window_bytes_written",None)
    for o in d.get("observations",[]):
        for k in list(o):
            if k.startswith("sparse_"): o.pop(k)
    return d
def spf(d): return [{k:v for k,v in o.items() if k.startswith("sparse_")} for o in d.get("observations",[])]
def files_digest(root):
    m={}
    for sub in ("supports","masks","observations"):
        for p in glob.glob(f"{root}/{sub}/*"):
            if os.path.isfile(p): m[f"{sub}/{os.path.basename(p)}"]=hashlib.sha256(open(p,"rb").read()).hexdigest()
    return m
def art(root):
    return {os.path.basename(p):hashlib.sha256(open(p,"rb").read()).hexdigest() for p in glob.glob(root+"/artifacts/*.spsv1")}
def main():
    b=run("baseline",PRIV+"/baseline",PRIV+"/ckpt_baseline",PRIV+"/sparse_baseline")
    ab=run("abort",PRIV+"/c2",PRIV+"/ckpt_c2",PRIV+"/sparse_c2",interrupt=6)
    rs=run("resume",PRIV+"/c2",PRIV+"/ckpt_c2",PRIV+"/sparse_c2")
    res={"baseline":b,"abort":ab,"resume":rs}
    if b["returncode"]==0 and rs["returncode"]==0 and not rs["failures"]:
        base=json.load(open(f"{PRIV}/baseline/{PID}/results/materialization_results.json"))
        c2=json.load(open(f"{PRIV}/c2/{PID}/results/materialization_results.json"))
        ids_b=sorted(o.get("observation_id") for o in base["observations"]); ids_c=sorted(o.get("observation_id") for o in c2["observations"])
        res["parity"]={"scientific_identical":sci(base)==sci(c2),"sparse_identical":spf(base)==spf(c2),
          "support_mask_observation_files_identical":files_digest(f"{PRIV}/baseline/{PID}")==files_digest(f"{PRIV}/c2/{PID}"),
          "terminal_observation_ids_identical":ids_b==ids_c,
          "sparse_artifacts_baseline":len(art(PRIV+"/sparse_baseline")),"sparse_artifacts_c2":len(art(PRIV+"/sparse_c2")),
          "sparse_artifact_sets_identical":art(PRIV+"/sparse_baseline")==art(PRIV+"/sparse_c2")}
    q=glob.glob(PRIV+"/*/_staging/_staging_quarantine/*")
    res["quarantine_entries"]=[os.path.basename(x) for x in q]
    json.dump(res,open(f"{RES}/resume_drill.json","w"),indent=2,sort_keys=True)
    print(json.dumps({"baseline_rc":b["returncode"],"abort":ab,"resume_rc":rs["returncode"],"resume_failures":rs.get("failures"),"parity":res.get("parity"),"quarantine":len(q)},indent=2))
if __name__=="__main__": main()
