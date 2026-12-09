"""Apply the same static, GUI and Harbor gates to every frozen Unity hint."""

import argparse

from concurrent.futures import ThreadPoolExecutor

import os
import shutil

import subprocess

import sys

from unity_flash import CAP,OUT,analyze,read,save

from pathlib import Path

from harbor_controls import run as controls



def summarize(ids,provider):

    rows=[]

    for slug in ids:

        folder=OUT/slug

        row=dict(id=slug)

        for name,path in (("static",folder/"static-result.json"),("runtime",folder/"runtime-result.json"),("harbor",folder/"harbor"/provider/"summary.json")):

            if path.exists():row[name]=read(path)

        rows.append(row)

    summary=dict(total=len(ids),static_plans=sum(r.get("static",{}).get("status")=="static_plan" for r in rows),

                 native_verified=sum(r.get("runtime",{}).get("status")=="qualified" for r in rows),

                 harbor_verified=sum(r.get("harbor",{}).get("admitted",False) for r in rows),games=rows)

    save(OUT/"batch-results.json",summary)

    lines=["# Unity WASM verification", "", f"{len(ids)} frozen builds; {summary['static_plans']} validated static plans; {summary['native_verified']} local control sets; {summary['harbor_verified']} accepted Harbor tasks.", "", "| Game | Final stage | Evidence |", "|---|---|---|"]

    for row in rows:

        slug=row["id"]

        if row.get("harbor",{}).get("admitted"):

            evidence=f"[WASM plan]({slug}/plan.json)  /  [source instructions]({slug}/method-evidence.json)  /  [local traces]({slug}/runtime.json)  /  [Harbor trials]({slug}/harbor/{provider}/summary.json)"

            stage="Harbor accepted"

        elif "harbor" in row:

            stage="Harbor controls incomplete";evidence=f"[trial results]({slug}/harbor/{provider}/summary.json)"

        elif "runtime" in row:

            stage=row["runtime"]["status"];evidence=f"[runtime result]({slug}/runtime-result.json) "+row["runtime"].get("reason","")

        elif "static" in row:

            stage=row["static"]["status"];evidence=f"[source result]({slug}/static-result.json) "+row["static"].get("reason","")

        else:stage="pending";evidence=""

        lines.append(f"| {slug} | {stage} | {evidence.replace('|','/').replace(chr(10),' ')} |")

    (OUT/"batch-report.md").write_text("\n".join(lines)+"\n",encoding="utf8")

    return summary



def main():

    ap=argparse.ArgumentParser();ap.add_argument("--provider",default="daytona");ap.add_argument("--workers",type=int,default=4);ap.add_argument("--report",action="store_true");a=ap.parse_args()

    ids=[r["id"] for r in read(CAP/"unity-metadata-audit.json") if any(p.get("hints") for p in r["packages"])]

    if not a.report:
        def one(slug):

            folder=OUT/slug
            if (folder/"harbor"/a.provider/"summary.json").exists():return

            if not (folder/"static-result.json").exists():analyze(slug)

            if read(folder/"static-result.json")["status"]!="static_plan":return

            if not (folder/"runtime-result.json").exists():

                try:subprocess.run([sys.executable,str(Path(__file__).with_name("unity_trials.py")),slug],timeout=900,check=True)

                except (subprocess.SubprocessError,OSError) as e:save(folder/"runtime-result.json",dict(status="runtime_incomplete",reason=str(e)[:250]))

            runtime=read(folder/"runtime-result.json")
            retry_record=folder/"gui-retry.json"
            if runtime.get("reason")=="No winning GUI witness within 20 decisions" and not retry_record.exists():
                for name in ("gui-decisions.json","replay.json","runtime-result.json"):
                    if (folder/name).exists():shutil.copyfile(folder/name,folder/("first-"+name))
                model=os.environ.get("Y8_VISUAL_RETRY_MODEL","Qwen3.8-Max")
                save(retry_record,dict(model=model,reason=runtime["reason"]))
                try:
                    subprocess.run([sys.executable,str(Path(__file__).with_name("unity_trials.py")),slug],env=dict(os.environ,Y8_VISUAL_MODEL=model),timeout=900,check=True)
                except (OSError,subprocess.SubprocessError) as exc:
                    save(folder/"runtime-result.json",dict(status="runtime_incomplete",reason=str(exc)[:250]))
            if read(folder/"runtime-result.json")["status"]=="qualified":controls(folder,a.provider,2)

        with ThreadPoolExecutor(a.workers) as pool:list(pool.map(one,ids))

    summary=summarize(ids,a.provider)

    print({k:v for k,v in summary.items() if k!="games"})

if __name__=="__main__":main()



