#!/usr/bin/env python3
import json,math,os,subprocess,time
S="/home/projects/research/morphology/analysis/erlking_sar_c2_recovery_pilot_v1"
PRIV="/home/projects/_erlking_sar_c2_operational_readiness_private"
BIN=PRIV+"/bin/sar-executor"
PROFILE=S+"/code/run_profile_tree.py"
SIDECAR="/home/projects/observability-platform/sar/materializer/sparse_artifact_producer.py"
RES=S+"/results"
PRODUCTS=["4922e1a8-c250-402b-b42a-5275ec3bff12","9484cbcc-c1d0-48d8-0de6-0107560caf95"]
PLANROOT="/home/projects/research/morphology/data/21_corrected_ocv_population/work/plans"
ENV_RSS=5905580032; ENV_TEMP=5637144576; STEP=256*1024*1024
def roundup(v): return int(math.ceil(v/STEP)*STEP)
def build_manifest(products,maxp,sario,execid,out,ckpt):
    src=[];jobs=[];sel=set()
    for pid in products:
        plan=json.load(open(f"{PLANROOT}/{pid}.json"))
        src.append({"product_id":pid,"plan_path":f"{PLANROOT}/{pid}.json","acquisition_id":""})
        i=0
        for b in plan.get("bursts",[]):
            for o in b.get("observations",[]):
                i+=1
                jobs.append({"observation_id":f"{pid}:{i}","product_id":pid,"asset_id":o["asset_id"],
                  "acquisition_id":o["acquisition_id"],"observation_geometry_id":o["observation_geometry_id"],
                  "scientific_contract_version":"OCV_V2"})
                sel.add("|".join([o["asset_id"],o["acquisition_id"],o["observation_geometry_id"]]))
    m={"schema":"erlking-sar-execution-manifest/1","execution_id":execid,"manifest_version":"1",
       "source_products":src,"observation_jobs":jobs,"scientific_contracts":{"OCV":"OCV_V2"},
       "resource_limits":{"max_concurrent_source_products":maxp,"global_sar_io_workers":sario,
         "global_ocv_compute_workers":3,"global_persistence_workers":4,"queue_capacity":32},
       "output_root":out,"checkpoint_root":ckpt,
       "evidence_policy":{"mode":"BEST_EFFORT","max_durable_evidence_bytes":2000000000},
       "source_provenance":"recovery pilot two small products"}
    return m,sorted(sel),len(jobs)
def run(label,products,maxp,sario,out,ckpt,sparse,rssenv,tmpenv):
    m,sel,nobs=build_manifest(products,maxp,sario,f"exec:pilot:{label}",out,ckpt)
    mp=f"{PRIV}/manifest_{label}.json"; sp=f"{PRIV}/selection_{label}.json"
    json.dump(m,open(mp,"w"),indent=2); json.dump(sel,open(sp,"w"),indent=2)
    ram=int(open("/proc/meminfo").read().split("MemAvailable:")[1].split()[0])*1024
    sv=os.statvfs("/home/projects"); disk=sv.f_bavail*sv.f_frsize
    cmd=["python3",PROFILE,"--output",f"{RES}/{label}_run.json","--stdout",f"{RES}/{label}_stdout.log",
         "--stderr",f"{RES}/{label}_stderr.log","--env-file","/home/projects/erlking_mvp/.env",
         "--sample-seconds","0.2","--",BIN,"--manifest",mp,"--sparse-enabled","--sparse-root",sparse,
         "--sparse-sidecar",SIDECAR,"--sparse-selection",sp,"--available-ram",str(ram),"--free-disk",str(disk),
         "--envelope-rss",str(rssenv),"--envelope-temp",str(tmpenv)]
    if maxp>1: cmd.append("--authorize-c2")
    subprocess.run(cmd,capture_output=True,text=True)
    rj=json.load(open(f"{RES}/{label}_run.json"))
    raw=open(f"{RES}/{label}_stdout.log").read().strip()
    outj=json.loads(raw) if raw else {}
    err=open(f"{RES}/{label}_stderr.log").read().strip()
    return {"label":label,"products":products,"observations":nobs,"max_products":maxp,
            "returncode":rj["returncode"],"wall_seconds":rj["wall_seconds"],
            "peak_process_tree_rss_bytes":rj["peak_process_tree_rss_bytes"],
            "pool_stats":outj.get("pool_stats"),"memory_stats":outj.get("memory_stats"),
            "disk_stats":outj.get("disk_stats"),"disk_preflight":outj.get("disk_preflight"),
            "per_product":outj.get("result",{}).get("Products",[]),
            "failures":outj.get("result",{}).get("Failures",{}),
            "stderr":err}
def main():
    for d in ("bin","out_cal1","ckpt_cal1","out_cal2","ckpt_cal2","out_pair","ckpt_pair","sparse_cal1","sparse_cal2","sparse_pair"):
        os.makedirs(f"{PRIV}/{d}",exist_ok=True)
    cal1=run("cal1",[PRODUCTS[0]],1,1,PRIV+"/out_cal1",PRIV+"/ckpt_cal1",PRIV+"/sparse_cal1",ENV_RSS,ENV_TEMP)
    cal2=run("cal2",[PRODUCTS[1]],1,1,PRIV+"/out_cal2",PRIV+"/ckpt_cal2",PRIV+"/sparse_cal2",ENV_RSS,ENV_TEMP)
    results={"calibration":[cal1,cal2]}
    if cal1["returncode"]==0 and cal2["returncode"]==0 and not cal1["failures"] and not cal2["failures"]:
        p1=cal1["per_product"][0]; p2=cal2["per_product"][0]
        rssenv=roundup(max(p1["PeakRSSBytes"],p2["PeakRSSBytes"])*1.10)
        tmpenv=roundup(max(p1["PeakTempBytes"],p2["PeakTempBytes"])*1.10)
        pair=run("pair",PRODUCTS,2,2,PRIV+"/out_pair",PRIV+"/ckpt_pair",PRIV+"/sparse_pair",rssenv,tmpenv)
        pair["rss_env"]=rssenv; pair["temp_env"]=tmpenv
        results["pair"]=pair
    else:
        results["pair"]={"label":"pair","status":"SKIPPED_CALIBRATION_FAILED"}
    json.dump(results,open(f"{RES}/pilot_runs.json","w"),indent=2,sort_keys=True)
    for k in ("calibration","pair"):
        v=results[k]
        print(k,json.dumps(v if isinstance(v,dict) else [{x:y for x,y in c.items() if x in ('label','returncode','wall_seconds','peak_process_tree_rss_bytes')} for c in v]))
if __name__=="__main__": main()
