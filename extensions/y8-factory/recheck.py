"""Replay a frozen catalog with the factory detectors; keep per-game results for resumption."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor,as_completed
import json
from pathlib import Path
from threading import Semaphore
from types import SimpleNamespace
from qualify import detect,qualify

def save(path,value):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf8")
    tmp.replace(path)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("ledger",type=Path);ap.add_argument("out",type=Path)
    ap.add_argument("--workers",type=int,default=10)
    ap.add_argument("--retry-incomplete",action="store_true")
    ap.add_argument("--retry-missing-scripts",action="store_true")
    args=ap.parse_args()
    rows=[json.loads(s) for s in args.ledger.read_text(encoding="utf8").splitlines()]
    ids=[r["id"] for r in rows]
    if len(ids)!=len(set(ids)):raise ValueError("Frozen catalog contains duplicate ids")
    out=args.out.resolve();dest=out/"results";dest.mkdir(parents=True,exist_ok=True)
    opts=SimpleNamespace(model="deepseek-flash",variants=1,environment="daytona")
    probes=Semaphore(2)
    def run(row):
        slug=row["id"]; path=dest/(slug+".json")
        if path.exists():
            old=json.loads(path.read_text(encoding="utf8"))
            retry={"entry_error","service_error","qualification_error"}
            if args.retry_incomplete:retry.add("source_fetch_incomplete")
            if args.retry_missing_scripts and old["status"]=="source_fetch_incomplete":
                from summarize_chain import category
                review=json.loads((out/"source-reviews"/(slug+".json")).read_text(encoding="utf8"))
                if category(old,review,row)=="referenced_script_missing":retry.add(old["status"])
            if old["status"]=="source_identified_unbound":
                from chain import external_completion
                review=json.loads((out/"source-reviews"/(slug+".json")).read_text(encoding="utf8"))
                if external_completion(review["citations"]):
                    review["status"]="external_completion_only"
                    save(out/"source-reviews"/(slug+".json"),review)
                    old.update(status=review["status"],chain_stage=review["status"])
                    save(path,old)
            if old["status"] not in retry:return old
        stage="source"
        try:
            cap=detect(row["metadata"],opts.model,out)
            result=dict(cap)
            if cap["status"]=="reader_candidate":
                stage="qualification"
                with probes:result=qualify(row["metadata"],row["judge"],out,opts,cap)
            if cap.get("source_review"):
                review=json.loads(Path(cap["source_review"]).read_text(encoding="utf8"))
                result["chain_stage"]=review["status"]
                result["citations"]=[c["role"] for c in review.get("citations",[])]
                result["reason"]=review["proposal"].get("explanation")
                if review["status"]=="source_insufficient" and any(k.lower().endswith(".loader.js") for k in review["files"]):
                    result["status"]="unity_loader_insufficient"
        except Exception as exc:
            import requests
            result=dict(status="qualification_error" if stage=="qualification" else ("service_error" if isinstance(exc,requests.RequestException) else "entry_error"),reason=str(exc)[:500])
        result["id"]=slug
        save(path,result);return result
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        records=[]
        for f in as_completed([pool.submit(run,r) for r in rows]):
            records.append(f.result())
            if len(records)%10==0:print(len(records),dict(Counter(r["status"] for r in records)),flush=True)
    records.sort(key=lambda r:r["id"])
    (out/"ledger.jsonl").write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in records),encoding="utf8")
    save(out/"summary.json",dict(total=len(records),stages=Counter(r["status"] for r in records)))
if __name__=="__main__":main()
