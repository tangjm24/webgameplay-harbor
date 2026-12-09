"""Run the autonomous reader on every offline-playable capture, with a durable ledger."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tarfile
import time
from types import SimpleNamespace
from uuid import uuid4

from free_probe import CAP, ROOT, complete, read, run


def save(path, value):
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf8")
    temp.replace(path)


def goal_for(game):
    if game["id"]=="world_flags_quiz_webgl":
        return "判断玩家在本局 World Flags Quiz 中是否已经答对过至少一道题。"
    response=complete(dict(model=os.environ["Y8_JUDGE_MODEL"],messages=[
        dict(role="system",content="Write one short natural-language gameplay task goal based on this public catalog description. Prefer clearing the first level if applicable. For a score or endless game choose one unambiguous native gameplay achievement. Never supply implementation hints, code, filenames or tools. Return only the goal."),
        dict(role="user",content=json.dumps({k:game[k] for k in ("title","description")},ensure_ascii=False))]))
    goal=response["choices"][0]["message"]["content"].strip()
    if not goal:raise ValueError("Empty task goal")
    return goal


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--workers",type=int,default=6)
    parser.add_argument("--retry-errors",action="store_true")
    parser.add_argument("--expand",action="store_true",help="Help an active batch by atomically claiming untouched games from the end of its queue.")
    parser.add_argument("--recover-capacity",action="store_true",help="Queue games previously denied a sandbox CPU slot.")
    parser.add_argument("--recover-transfer",action="store_true",help="Queue games interrupted during archive upload or download.")
    args=parser.parse_args()
    if args.expand and args.retry_errors:parser.error("Use separate workers for expansion and retries")
    directory=args.directory.resolve()
    directory.mkdir(parents=True,exist_ok=True)
    catalog={r["id"]:r["metadata"] for line in (ROOT/"build/y8-factory-run/ledger.jsonl").read_text("utf8").splitlines() if (r:=json.loads(line)).get("metadata")}
    manifest=directory/"cohort.json"
    if not manifest.exists():
        ids=sorted(p.parent.name for p in CAP.glob("*/result.json") if read(p).get("status")=="offline_playable")
        save(manifest,ids)
    ids=read(manifest)
    recovery=args.recover_capacity or args.recover_transfer
    if recovery:
        queued=[]
        for slug in ids:
            folder=directory/slug
            record=folder/"result.json"
            if not record.exists():continue
            row=read(record)
            error=row.get("error","").lower()
            kind="transfer" if args.recover_transfer else "capacity"
            relevant=any(k in error for k in ("failed to upload","failed to download")) if args.recover_transfer else "total cpu limit exceeded" in error
            if row["status"]=="execution_error" and relevant:
                save(folder/(Path(row["run"]).name+"-"+kind+".json"),row)
                save(record,dict(id=slug,status=kind+"_queued",run=row["run"]))
                queued.append(slug)
        ids=queued
        print(f"{len(ids)} games queued for recovery",flush=True)
    def attempt(slug):
        folder=directory/slug
        record=folder/"result.json"
        if args.expand:
            if folder.exists():return
            staging=directory/(".claim-"+uuid4().hex)
            staging.mkdir()
            save(staging/"result.json",dict(id=slug,status="in_progress",run=str(folder),worker_pid=os.getpid()))
            try:
                staging.rename(folder)
            except OSError:
                (staging/"result.json").unlink()
                staging.rmdir()
                if folder.exists():return
                raise
        else:folder.mkdir(exist_ok=True)
        if not args.expand and not recovery and record.exists():
            previous=read(record)
            while previous["status"] in ("in_progress","capacity_queued","transfer_queued"):
                time.sleep(5)
                previous=read(record)
            report=Path(previous["run"])/"agent-report.txt"
            empty_reply=previous["status"]=="no_deliverable" and report.is_file() and not report.read_text("utf8").strip()
            if not args.retry_errors or not (previous["status"]=="execution_error" or empty_reply):return previous
            save(folder/(Path(previous["run"]).name+"-error.json"),previous)
        goalfile=folder/"goal.json"
        stage="goal"
        run_dir=folder/uuid4().hex[:12]
        try:
            if not goalfile.exists():save(goalfile,{"goal":goal_for(catalog[slug])})
            stage="sandbox_or_agent"
            run(SimpleNamespace(game=slug,goal=read(goalfile)["goal"],box=None,output_dir=run_dir))
            stage="artifact_inventory"
            with tarfile.open(run_dir/"reader-results.tar.gz") as archive:
                files=[m.name for m in archive if m.isfile() and m.size>0]
            row=dict(id=slug,status="files_delivered" if files else "no_deliverable",files=files)
        except Exception as exc:
            row=dict(id=slug,status="execution_error",stage=stage,error=f"{type(exc).__name__}: {str(exc)[:500]}")
        row["run"]=str(run_dir)
        save(record,row)
        print(slug,row["status"],flush=True)
        if args.expand and row["status"]=="execution_error" and any(s in row["error"].lower() for s in ("quota","too many requests","429","resource limit")):
            time.sleep(60)
        return row
    with ThreadPoolExecutor(args.workers) as pool:rows=list(pool.map(attempt,reversed(ids) if args.expand else ids))
    if args.expand or recovery:return
    save(directory/"summary.json",dict(requested=len(ids),statuses=dict(Counter(r["status"] for r in rows)),games=rows))

if __name__=="__main__":main()
