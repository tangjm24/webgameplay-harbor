"""Replay the four independently observed cases in Harbor, using a separate trial for each."""
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import uuid
from qualify import ROOT
from grade import reward as state_reward
from offline_results import read, write

def run(folder, environment, workers, cases_to_run=None, *, candidate_records=None, candidate_directory=None):
    if candidate_records is None:
        proof=read(folder/"qualified.json")
        records=read(folder/"runtime.json")
        directory=folder/"harbor"/environment
    else:
        import hashlib
        ref=folder/"task/environment/referee"
        proof=dict(scores=dict(empty=0,near=0,known=1,repeat=1),build=hashlib.sha256((ref/"native.js").read_bytes()+(ref/"assets.sha256").read_bytes()).hexdigest())
        records=candidate_records
        directory=candidate_directory
    def trial(case):
        agent="nop" if case=="empty" else "extensions.arcade.oracle:Replay"
        case_dir=directory/case
        dest=case_dir/"result.json"
        oracle=case_dir/"oracle.json"
        if dest.exists():
            old=read(dest)
            if old.get("valid") and old.get("build")==proof["build"] and old.get("reward")==proof["scores"][case] and oracle.exists() and read(oracle)[0]["witness"]==records[case]["actions"]:return old
            write(case_dir/(old["job"]+"-outcome.json"),old)
        case_dir.mkdir(parents=True,exist_ok=True)
        oracle=case_dir/"oracle.json"
        write(oracle,[dict(game="candidate",seed=17,qualified=True,witness=records[case]["actions"])])
        name=f"y8-{case}-{uuid.uuid4().hex[:9]}"
        env=dict(os.environ,ARCADE_REPORT=str(oracle),ARCADE_INSTANCE="candidate-17",PYTHONPATH=str(ROOT),PYTHONIOENCODING="utf-8",PYTHONUTF8="1")
        harbor=Path.home()/".local/bin/harbor.exe"
        row=dict(job=name,case=case,environment=environment,build=proof["build"],valid=False)
        if (folder/"event-plan.json").exists():env["GAME_GUI_TRANSPORT_TIMEOUT"]="120"
        try:
            with (case_dir/(name+".log")).open("wb") as output:
                proc=subprocess.run([str(harbor),"run","-p",str(folder/"task"),"-e",environment,"-a",agent,"--job-name",name],cwd=ROOT,env=env,stdout=output,stderr=subprocess.STDOUT,timeout=3000 if (folder/"event-plan.json").exists() else 1400)
            row["exit"]=proc.returncode
            path,=(ROOT/"jobs"/name).glob("*/result.json")
            official=read(path)
            row["trial"]=str(path)
            if official.get("exception_info"):
                info=official["exception_info"];row["error_type"]=info.get("exception_type");raise ValueError(str(info.get("exception_message",""))[:400])
            reward=official["verifier_result"]["rewards"]["reward"]
            verifier=path.parent/"verifier"
            row.update(reward=reward,state=read(verifier/"state.json"),video_bytes=(verifier/"gameplay.webm").stat().st_size)
            goal=read(folder/"task/tests/goal.json")
            native_reward=state_reward(row["state"],goal)
            same_state=native_reward==reward
            row["native_reward"]=native_reward
            row["valid"]=bool(same_state and official["finished_at"] and float((verifier/"reward.txt").read_text())==reward and row["video_bytes"]>0 and reward==proof["scores"][case])
        except Exception as exc:row["error"]=str(exc)[:450]
        write(dest,row);print(case,row.get("reward"),row.get("error_type"),row["valid"],flush=True)
        return row
    with ThreadPoolExecutor(workers) as pool:cases=list(pool.map(trial,cases_to_run or records))
    if cases_to_run:return
    write(directory/"summary.json",dict(cases=cases,admitted=candidate_records is None and {c["case"]:c["valid"] for c in cases if c["case"] in ("empty","known")}=={"empty":True,"known":True}))

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("folder",type=Path);parser.add_argument("--environment",default="daytona");parser.add_argument("--workers",type=int,default=4)
    parser.add_argument("--only",choices=("empty","near","known","repeat"))
    args=parser.parse_args();run(args.folder.resolve(),args.environment,args.workers,[args.only] if args.only else None)

