"""Run each offline game independently through source discovery, local controls and Harbor."""
import argparse
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from harbor_controls import run as harbor
from unity_flash import CAP, OUT, read

HERE=Path(__file__).resolve().parent
RESULTS=OUT.parent/"game-verifiers"
EXPECTED={"empty":0,"known":1}

def save(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf8")
    temporary.replace(path)

def previous_controls(folder,provider,manifest):
    paths=[folder/"harbor"/provider/"summary.json",*folder.glob(f"runs/*/harbor/{provider}/summary.json")]
    finished=[p for p in paths if p.is_file()]
    if not finished:return None
    summary=max(finished,key=lambda p:p.stat().st_mtime_ns)
    run_folder=summary.parents[2]
    proof=read(run_folder/"qualified.json")
    native=run_folder/"task/environment/referee/cache.json"
    if native.exists():
        cache=read(native)["bindings"]
        if set(cache)!=set(manifest):return None
        # Instrumented assets are additional files. The original content-addressed
        # assets in the sealed task still identify the exact source capture.
        assets=run_folder/"task/environment/game"
        if any(not (assets/r["sha256"]).is_file() for r in manifest.values()):return None
    else:
        source=run_folder/"source-review.json"
        if not source.exists():return None
        hashes={r["sha256"] for r in manifest.values()}
        if not set(read(source)["files"].values())<=hashes:return None
    cases=read(summary)["cases"]
    if any(r.get("build")!=proof["build"] for r in cases):return None
    scores={r["case"]:r.get("reward") for r in cases}
    cases=[r for r in cases if r["case"] in EXPECTED]
    accepted=len(cases)==2 and all(scores.get(k)==v for k,v in EXPECTED.items())
    if accepted:
        for case in cases:
            trial=Path(case["trial"])
            verifier=trial.parent/"verifier"
            if not trial.is_file() or not (verifier/"gameplay.webm").is_file() or not (verifier/"reward.txt").is_file():
                return dict(status="evidence_unavailable",reason="Missing trial, reward or video artifact",evidence=str(summary))
            from grade import reward
            state_file=verifier/"state.json"
            if not state_file.is_file() or reward(read(state_file),read(run_folder/"task/tests/goal.json"))!=case["reward"]:
                return dict(status="evidence_unavailable",reason="Archived native state mismatch",evidence=str(summary))
            official=read(trial)
            if (not official.get("finished_at") or official.get("exception_info")
                or official["verifier_result"]["rewards"]["reward"]!=case["reward"]
                or float((verifier/"reward.txt").read_text())!=case["reward"]
                or (verifier/"gameplay.webm").stat().st_size==0):
                return dict(status="evidence_unavailable",reason="Archived trial evidence mismatch",evidence=str(summary))
    failed=[r for r in cases if not r.get("valid")]
    reason=", ".join(f"{r['case']}={r.get('error_type') or r.get('reward')}" for r in failed)
    return dict(status="accepted" if accepted else "harbor_failed",evidence=str(summary),scores=scores,reason=reason)

def run_unity(slug,folder,stage,browsers,active_steps):
    from unity_events import analyze
    from unity_terminal import observe,review
    from unity_flash import analyze as field_review
    terminal=folder/"terminal-review"
    visuals=terminal/"observations.json"
    if not (terminal/"terminal-source.json").exists() or not visuals.exists() or not all(
        "deepseek" in str(d.get("review",{}).get("model","")).lower() for d in read(visuals)["decisions"]
    ):
        observations=read(visuals)["decisions"] if visuals.exists() and os.environ.get("Y8_REUSE_FRAMES")=="1" else []
        if not observations or not all(
            "deepseek" in str(d.get("review",{}).get("model","")).lower()
            and (terminal/d["frame"]).is_file()
            and hashlib.sha256((terminal/d["frame"]).read_bytes()).hexdigest()==d.get("sha256") for d in observations
        ):
            with browsers:observations=asyncio.run(observe(slug,active_steps))
        review(slug,observations)
    kind=read(terminal/"terminal-source.json")["proposal"].get("kind","unresolved")
    facts=dict(triage_outcome=kind,terminal_evidence=str(visuals))
    cached=folder/"event-plan.json"
    event_status=folder/"event-result.json"
    source_hashes={v["sha256"] for v in read(CAP/slug/"manifest.json").values()}
    origin=folder/"wasm-origin.json"
    if origin.exists() and read(origin)["packed"] in source_hashes:source_hashes.add(read(origin)["decoded"])
    from source_explorer import VERSION
    match=cached.exists() and read(cached).get("exploration_version")==VERSION and read(cached).get("wasm_sha256") in source_hashes
    if not (folder/"plan.json").exists():
        if os.environ.get("Y8_FRESH_EXPLORATION")=="1" or not (match and event_status.exists() and read(event_status).get("status")=="event_plan"):
            analyze(slug)
        result=read(folder/"event-result.json")
        if result["status"]=="execution_error":return dict(**facts,status="execution_error",stage="source",reason=result["reason"])
        if result["status"]!="event_plan":
            if kind=="scored_round":
                    return dict(**facts,status="unsupported_goal",reason=result["reason"])
            if not (folder/"static-result.json").exists():field_review(slug)
            if not (folder/"plan.json").exists():
                return dict(**facts,status="source_unproven",reason=result["reason"])
    plan=folder/("plan.json" if (folder/"plan.json").exists() else "event-plan.json")
    verified_plan=read(plan)
    facts["outcome"]=verified_plan.get("objective","level_win")
    if verified_plan.get("wasm_sha256") not in source_hashes:
        return dict(**facts,status="source_unproven",reason="Source plan and offline manifest refer to different builds.")
    if stage=="source":return dict(**facts,status="source_candidate",evidence=str(plan))
    env=dict(os.environ,Y8_STRICT_BOUNDARY="1",Y8_PARALLEL_CONTROLS="0")
    with browsers:
        subprocess.run([sys.executable,str(HERE/"unity_trials.py"),slug],env=env,check=True,timeout=2400)
    result=read(folder/"runtime-result.json")
    if result["status"]!="qualified":return dict(**facts,status="local_failed",reason=result.get("reason",""))
    return dict(**facts,status="local_pass",evidence=str(folder/"qualified.json"))

def evaluate(slug,stage,provider,browsers,cloud_slots,active_steps):
    stage_name="offline"
    result={"id":slug}
    try:
        capture=CAP/slug
        if read(capture/"result.json").get("status")!="offline_playable":
            return dict(result,status="offline_unconfirmed")
        manifest=read(capture/"manifest.json")
        result["manifest_hash"]=hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()
        paths=[urlsplit(u).path.lower() for u in manifest]
        if any(p.endswith("/c3runtime.js") for p in paths):engine="construct3"
        elif any(re.search(r"\.wasm(?:\.(?:gz|br|unityweb))?$",p) for p in paths) and any(".data" in p for p in paths):engine="unity_wasm_candidate"
        else:return dict(result,status="unsupported_build",reason="No registered native-source adapter matched the manifest.")
        result["engine"]=engine
        folder=capture/"native-test" if engine=="construct3" else OUT/slug
        old=previous_controls(folder,provider,manifest)
        if old:return dict(result,**old,previous_run=True)
        if stage=="inventory":return dict(result,status="eligible")
        stage_name="source"
        if engine=="construct3":
            from construct3_qualification import check,prepare,source_review
            from unity_terminal import observe
            (OUT/slug).mkdir(exist_ok=True)
            with browsers:leads=asyncio.run(observe(slug,active_steps))
            target=prepare(dict(id=slug,entry=next(iter(manifest))))
            try:source_review(target,leads)
            except ValueError as exc:
                return dict(result,status="source_unproven",reason=str(exc),terminal_evidence=str(OUT/slug/"terminal-review/observations.json"))
            if stage=="source":
                return dict(result,status="source_candidate",outcome="round_score",evidence=str(target/"source-review.json"))
            stage_name="construct3_controls"
            try:
                with browsers:asyncio.run(check(dict(id=slug,entry=next(iter(manifest)))))
            except ValueError as exc:
                return dict(result,status="local_failed",reason=str(exc))
            local=dict(status="local_pass",evidence=str(folder/"qualified.json"))
        else:
            folder.mkdir(parents=True,exist_ok=True)
            local=run_unity(slug,folder,stage,browsers,active_steps)
        result.update(local)
        if stage!="harbor" or local["status"]!="local_pass":return result
        stage_name="harbor"
        with cloud_slots:harbor(folder,provider,2)
        result.update(previous_controls(folder,provider,manifest))
        return result
    except Exception as exc:
        return dict(result,status="execution_error",stage=stage_name,reason=f"{type(exc).__name__}: {str(exc)[:350]}")

def resume_or_evaluate(slug,args,output,browsers,cloud_slots,revision):
    capture=CAP/slug
    digest=hashlib.sha256()
    for name in ("manifest.json","result.json"):
        path=capture/name
        if path.is_file():digest.update(path.read_bytes())
    signature=[revision,digest.hexdigest(),args.terminal_actions,os.environ.get("Y8_JUDGE_MODEL"),os.environ.get("Y8_GUI_STEPS","20"),os.environ.get("Y8_SOURCE_ROUNDS","5")]
    record=output/"games"/(slug+".json")
    if record.exists() and not args.retry and args.through!="inventory":
        old=read(record)
        if old.get("signature")==signature and old["status"] in {"source_unproven","unsupported_goal","unsupported_build","offline_unconfirmed","local_failed"}:
            return old
    row=evaluate(slug,args.through,args.provider,browsers,cloud_slots,args.terminal_actions)
    return dict(row,signature=signature)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids",nargs="*")
    parser.add_argument("--through",choices=["inventory","source","local","harbor"],default="harbor")
    parser.add_argument("--workers",type=int,default=5)
    parser.add_argument("--browsers",type=int,default=2)
    parser.add_argument("--terminal-actions",type=int,default=8)
    parser.add_argument("--provider",default="daytona")
    parser.add_argument("--report",action="store_true")
    parser.add_argument("--retry",action="store_true",help="Revisit previously skipped local or source cases.")
    args=parser.parse_args()
    if args.terminal_actions<0:parser.error("Negative GUI action budget")
    if min(args.workers,args.browsers)<1:parser.error("Concurrency must be positive")
    ids=list(dict.fromkeys(args.ids)) or sorted(p.parent.name for p in CAP.glob("*/result.json"))
    if any(not re.fullmatch(r"[\w-]+",s) for s in ids):parser.error("Invalid catalog ID")
    browsers=BoundedSemaphore(args.browsers);cloud_slots=BoundedSemaphore(1)
    output=RESULTS/args.provider/args.through
    if not args.report:
        files=sorted(HERE.glob("*.py"))
        revision=hashlib.sha256(b"".join(file.read_bytes() for file in files)).hexdigest()
        with ThreadPoolExecutor(args.workers) as pool:
            tasks={pool.submit(resume_or_evaluate,s,args,output,browsers,cloud_slots,revision):s for s in ids}
            for future in as_completed(tasks):
                try:row=future.result()
                except Exception as exc:row=dict(id=tasks[future],status="execution_error",stage="intake",reason=str(exc)[:350])
                save(output/"games"/(row["id"]+".json"),row)
    rows=[read(output/"games"/(s+".json")) for s in ids if (output/"games"/(s+".json")).exists()]
    summary=dict(requested=len(ids),processed=len(rows),statuses=dict(Counter(r["status"] for r in rows)),games=rows)
    save(output/"summary.json",summary)
    lines=["# Game verifier results","",f"Stage: {args.through}. Processed {len(rows)} of {len(ids)} games.","","| Game | Status | Evidence |","|---|---|---|"]
    for row in rows:
        slug=row["id"]
        note=str(row.get("reason") or row.get("outcome") or "").replace("|","/").replace("\n"," ")
        lines.append(f"| [{slug}](games/{slug}.json) | {row['status']} | {note} |")
    (output/"report.md").write_text("\n".join(lines)+"\n",encoding="utf8")
    print(f"{output}: {len(rows)}/{len(ids)}",summary["statuses"])

if __name__=="__main__":main()

