"""Detect a supported state reader, validate it offline, then assemble and certify a Harbor task."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
from protocol import seed_script
from audit import assess
from urllib.parse import urlsplit
from source_judge import sources,render,verify_assets,sha
from chain import review as inspect, VERSION, PROMPT

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
def browser_python():
    if os.environ.get("Y8_BROWSER_PYTHON"):return os.environ["Y8_BROWSER_PYTHON"]
    previous=Path(os.environ.get("APPDATA",""))/"uv/tools/harbor/Scripts/python.exe"
    return str(previous) if previous.is_file() else sys.executable

def assemble(folder,goal):
    report=json.loads((folder/"source-review.json").read_text(encoding="utf8"))
    verify_assets(report,folder/"assets")
    if (folder/"native.js").read_text(encoding="utf8")!=render(report["binding"]):
        raise ValueError("Reader differs from the reviewed binding")
    seed=seed_script(json.loads((folder/"candidate.json").read_text(encoding="utf8")).get("seed",17))
    task=folder/"task";env=task/"environment";ref=env/"referee"
    ref.mkdir(parents=True,exist_ok=True)
    tests=task/"tests";tests.mkdir(exist_ok=True)
    shutil.copytree(folder/"assets",env/"game",dirs_exist_ok=True)
    for name in ["Dockerfile","gui_client.py"]:shutil.copy2(ROOT/"environment"/name,env/name)
    for name in ["gui.py","start.sh"]:shutil.copy2(ROOT/"environment/referee"/name,ref/name)
    session=(ROOT/"environment/referee/session.py").read_text()
    anchor="        fixture ="
    if session.count(anchor)!=1:raise RuntimeError("unsupported session bootstrap")
    if report["binding"]["reader"]=="construct3_event":
        hook=(HERE/"construct3_capture.js").read_text()
        session=session.replace(anchor,f"        await page.add_init_script({hook!r})\n"+anchor)
    (ref/"session.py").write_text(session.replace(anchor,f"        await page.add_init_script({seed!r})\n"+anchor))
    shutil.copy2(folder/"native.js",ref)
    files=sorted(f for f in (env/"game").rglob("*") if f.is_file())
    manifest="".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.relative_to(env/'game').as_posix()}\n" for f in files)
    (ref/"assets.sha256").write_text(manifest)
    shutil.copy2(ROOT/"tests/test.sh",tests)
    shutil.copy2(HERE/"grade.py",tests)
    (tests/"goal.json").write_text(json.dumps(goal))
    shutil.copy2(ROOT/"task.toml",task)
    (task/"instruction.md").write_text(f"Play using the GUI. Reach a current score of at least {goal['threshold']} and leave that round on screen.")
    return task,hashlib.sha256(manifest.encode()).hexdigest()

def certify(folder,task,witness,environment):
    report=folder/"oracle.json"
    report.write_text(json.dumps([{"game":"candidate","seed":17,"qualified":True,"witness":witness}]))
    env=dict(os.environ,ARCADE_REPORT=str(report),ARCADE_INSTANCE="candidate-17",PYTHONPATH=str(ROOT),PYTHONIOENCODING="utf-8",PYTHONUTF8="1")
    harbor=os.environ.get("Y8_HARBOR") or shutil.which("harbor") or str(Path.home()/".local/bin/harbor.exe")
    results={}
    for case,agent in [("empty","nop"),("known","extensions.arcade.oracle:Replay")]:
        name="y8-auto-"+uuid.uuid4().hex[:12]
        proc=subprocess.run([harbor,"run","-p",str(task),"-e",environment,"-a",agent,"--job-name",name],env=env,cwd=ROOT,timeout=1800)
        path,=(ROOT/"jobs"/name).glob("*/result.json")
        trial=json.loads(path.read_text(encoding="utf8"))
        if not trial.get("finished_at") or trial.get("exception_info"):raise RuntimeError(f"infrastructure: {path}")
        score=trial["verifier_result"]["rewards"]["reward"]
        verifier=path.parent/"verifier"
        if float((verifier/"reward.txt").read_text())!=score or not (verifier/"gameplay.webm").stat().st_size:
            raise ValueError(f"Inconsistent trial artifacts: {path}")
        results[case]={"trial":str(path),"reward":score,"cli_exit":proc.returncode}
    return results

def detect(row,model,out):
    if not row["entry"]:return {"status":"missing_entry"}
    # Probe original runtime features independently of the judge's claims.
    entry=row["entry"]
    if urlsplit(entry).scheme not in ("http","https"):return {"status":"unsupported_entry"}
    files,missing,entry=sources(entry)
    target=out/"source-reviews"/(row["id"]+".json")
    previous=json.loads(target.read_text(encoding="utf8")) if target.exists() else {}
    reusable=(previous.get("version")==VERSION and previous.get("requested_model")==model and
              previous.get("prompt_sha256")==sha(PROMPT.encode()) and previous.get("missing")==list(missing) and
              previous.get("files")=={name:sha(data) for name,data in files.items()})
    report=previous if reusable else inspect(files,model,missing)
    report["requested_model"]=model
    report["effective_entry"]=entry
    report["entry_sha256"]=report["files"]["index.html"]
    if report["status"] in {"reader_candidate","source_identified_unbound"}:
        archive=out/"cited-assets";archive.mkdir(exist_ok=True,parents=True)
        for name in {c["file"] for c in report["citations"]}:
            (archive/report["files"][name]).write_bytes(files[name])
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    return {"status":report["status"],"entry_sha256":report["entry_sha256"],"source_review":str(target),"effective_entry":entry}

def qualify(row,review,out,args,capability=None):
    capability=capability or detect(row,args.model,out)
    if capability["status"]!="reader_candidate":return capability
    row=dict(row,entry=capability.get("effective_entry",row["entry"]))
    base=out/"candidates"/row["id"]/capability["entry_sha256"][:16]
    variants=[]
    for index in range(getattr(args,"variants",1)):
        seed=17 if index==0 else int.from_bytes(hashlib.sha256(f"{row['id']}/{index}".encode()).digest()[:4],"big")
        result=verify_instance(dict(row,seed=seed),base/f"seed-{seed}",args.environment,args.model,Path(capability["source_review"]))
        variants.append(dict(seed=seed,**result))
        if index==0 and result["status"]!="admitted":break
    return {"status":"admitted" if any(v["status"]=="admitted" for v in variants) else variants[0]["status"],"instances":variants,"source_review":capability["source_review"]}

def verify_instance(row,folder,environment,model,source_report):
    folder.mkdir(exist_ok=True,parents=True)
    shutil.copy2(source_report,folder/"source-review.json")
    report=json.loads(source_report.read_text(encoding="utf8"))
    (folder/"native.js").write_text(render(report["binding"]),encoding="utf8")
    (folder/"candidate.json").write_text(json.dumps(row,ensure_ascii=False),encoding="utf8")
    subprocess.run([browser_python(),str(HERE/"browser_probe.py"),str(folder)],check=True,timeout=1000)
    proof=json.loads((folder/"qualification.json").read_text())
    if proof["status"]!="verified":return {"status":proof["status"],"evidence":str(folder/"qualification.json")}
    audit=assess(row,proof,model)
    (folder/"trajectory-review.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding="utf8")
    if audit["alignment"]!="aligned" or audit["quality"]<1:return {"status":"objective_not_grounded","audit":audit}
    task,build=assemble(folder,proof["goal"])
    trials=certify(folder,task,proof["witness"],environment)
    ok=trials["empty"]["reward"]==0 and trials["known"]["reward"]==1
    return {"status":"admitted" if ok else "harbor_replay_mismatch","engine":proof["goal"]["engine"],"build":build,
            "goal":proof["goal"],"trials":trials,"audit":audit,"evidence":str(folder/"qualification.json")}

