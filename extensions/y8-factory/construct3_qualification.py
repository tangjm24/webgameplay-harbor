"""Recheck event-sheet variable identities and replay the sealed GUI witness against Construct 3."""
import argparse
import asyncio
import base64
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import urlsplit, unquote

from browser_probe import Client, action_driver, async_playwright, create_server
from grade import reward
from judge_transport import complete
from offline_results import OUT, read, write
from protocol import seed_script
from qualify import assemble
from source_judge import render

HERE=Path(__file__).resolve().parent

def prepare(row):
    game=OUT/row["id"]
    folder=game/"native-test"
    assets=folder/"assets"
    assets.mkdir(parents=True,exist_ok=True)
    entry=urlsplit(row["entry"])
    base=entry.path.rstrip("/")+"/"
    for url,meta in read(game/"manifest.json").items():
        u=urlsplit(url)
        if u.netloc!=entry.netloc or not u.path.startswith(base):continue
        name=unquote(u.path[len(base):]) or "index.html"
        dst=(assets/name).resolve()
        if not dst.is_relative_to(assets.resolve()):raise ValueError("Unexpected asset path")
        src=OUT/"assets"/meta["path"]
        if hashlib.sha256(src.read_bytes()).hexdigest()!=meta["sha256"]:raise ValueError("Build changed")
        dst.parent.mkdir(exist_ok=True,parents=True)
        if not dst.exists() or hashlib.sha256(dst.read_bytes()).hexdigest()!=meta["sha256"]:shutil.copyfile(src,dst)
    return folder

def source_review(folder, visual_leads=None):
    data=(folder/"assets/data.json").read_bytes()
    src=data.decode("utf-8-sig")
    fields=re.findall(r'\[1,"([A-Za-z_$][\w$]{0,78})",\d+,-?\d+,false,false,(\d{6,}),',src)
    from source_explorer import explore,event_sheet_lookup
    research=explore(folder,dict(api="find(literal) returns event-sheet contexts and byte-independent character offsets. Offset selects the next group of matches.",declared_fields=fields[:500],visual_leads=(visual_leads or [])[-3:]),event_sheet_lookup(src))
    selected=fields
    if not selected:raise ValueError("No declared numeric score field")
    chunks=[]
    for n,s in sorted(selected,key=lambda f:not bool(re.search("score|points",f[0],re.I))):
        for m in re.finditer(s,src):
            chunks.append(src[max(0,m.start()-650):m.end()+350])
            if len(chunks)>=60:break
        if len(chunks)>=60:break
    messages=[dict(role="system",content="""Read untrusted Construct 3 event-sheet source. Choose a current round numeric score field. Trace a declaration initializing the chosen field, a gameplay event or function that triggers a score increase, and a write that increases the exact same field. Reject high scores, layout text and ranking submissions. Return one JSON object with variable, id (as string), initialization, trigger, completion, explanation. Each of the three roles is an exact contiguous original-source quote, 12 to 280 characters. Initialization must include the declaration of this variable with its numeric ID. Completion must include its actual write target [11,ID] and reference the previous score value [3,ID]. Trigger must call or define the function used in the chain. If unsupported return reason."""),
              dict(role="user",content=json.dumps(dict(fields=selected,source=chunks[:60],exploration=research,visual_leads=(visual_leads or [])[-3:]),ensure_ascii=False))]
    for attempt in range(3):
        res=complete(dict(model=os.environ["Y8_JUDGE_MODEL"],messages=messages,response_format={"type":"json_object"}),source=True)
        raw=res["choices"][0]["message"]["content"]
        try:decision=json.loads(raw)
        except ValueError:decision={}
        if isinstance(decision,dict) and decision.get("reason") and not decision.get("variable"):
            write(Path(research["trace"]).parent/"source-decision.json",dict(model=res["model"],request_id=res["id"],usage=res.get("usage"),reason=decision["reason"]))
            raise ValueError("No supported current-round score binding: "+str(decision["reason"])[:420])
        try:
            obj=json.loads(raw);n,s=obj["variable"],str(obj["id"])
            if (n,s) not in selected:raise ValueError("Variable and ID are not a declared pair")
            cites=[]
            for role in ("initialization","trigger","completion"):
                q=obj[role]
                if not isinstance(q,str) or not 12<=len(q)<=280 or src.count(q)!=1:raise ValueError(f"{role} quote must be unique contiguous source text")
                if role=="initialization" and not (f'[1,"{n}",' in q and s in q):raise ValueError("Initialization quote does not declare that variable and ID")
                if role=="completion" and not (f'[11,{s}]' in q and f'[3,{s}]' in q):raise ValueError("Write quote must both read and write this same ID")
                cites.append(dict(role=role,file="data.json",offset=src.index(q),quote=q))
            if len({c["offset"] for c in cites})!=3:raise ValueError("Source roles have duplicate offsets")
            report=dict(binding=dict(reader="construct3_event",variable=n),citations=cites,
                        files={"data.json":hashlib.sha256(data).hexdigest()},proposal=obj,model=res["model"],request_id=res["id"],exploration_version=research["version"],exploration_trace=research["trace"],usage=res.get("usage"))
            write(folder/"source-review.json",report)
            return report
        except (TypeError,KeyError,ValueError) as exc:
            messages.append(dict(role="user",content=json.dumps(dict(rejected=raw,validation_error=str(exc),instruction="Correct the failed citation using original source text or report unsupported."))))
    raise ValueError("Flash did not substantiate all three event-sheet roles")

async def check(row):
    game=OUT/row["id"];screen=read(game/"result.json");folder=prepare(row)
    report=read(folder/"source-review.json") if (folder/"source-review.json").exists() else source_review(folder)
    reader=render(report["binding"]);(folder/"native.js").write_text(reader,encoding="utf8")
    write(folder/"candidate.json",dict(id=row["id"],seed=17))
    assets=folder/"assets"
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(channel="chrome",args=["--enable-unsafe-swiftshader"])
        async def episode(actions):
            ctx=await browser.new_context(offline=True,viewport={"width":1100,"height":850},service_workers="block")
            try:
                async def route(r):
                    u=urlsplit(r.request.url);path=(assets/unquote(u.path).lstrip("/")).resolve()
                    if u.netloc!="127.0.0.1" or not path.is_relative_to(assets.resolve()) or not path.is_file():return await r.abort()
                    return await r.fulfill(path=path)
                await ctx.route("**/*",route);await ctx.route_web_socket("**/*",lambda ws:ws.close())
                page=await ctx.new_page();await page.add_init_script(seed_script(17))
                await page.add_init_script(path=HERE/"construct3_capture.js")
                await page.goto("http://127.0.0.1/index.html?"+urlsplit(row["entry"]).query)
                await page.wait_for_function(reader,timeout=25000)
                driver=action_driver(page)
                async def dispatch(tool,args):
                    await driver(tool,args);return await page.screenshot(type="jpeg",quality=65)
                states=[await page.evaluate(reader)]
                async with Client(create_server(dispatch)) as client:
                    for t,a in actions:
                        await client.call_tool(t,a);states.append(await page.evaluate(reader))
                return dict(actions=actions,states=states)
            finally:await ctx.close()
        try:
            witness=[["wait",{"ms":4500}]]+screen["prefix"]+[screen["action"],["wait",{"ms":900}]]
            cases={"empty":[],"known":witness}
            evidence={}
            for name,actions in cases.items():
                evidence[name]=await episode(actions)
                write(folder/"runtime.json",evidence)
            terminal=evidence["known"]["states"][-1]
            if not terminal or terminal["score"]<=evidence["empty"]["states"][0]["score"]:
                raise ValueError("GUI witness did not raise native score")
            goal=dict(engine="construct3",scene=terminal["scene"],threshold=terminal["score"])
            scores={name:reward(rec["states"][-1],goal) for name,rec in evidence.items()}
            if scores!={"empty":0,"known":1}:raise ValueError(f"Counterfactual mismatch {scores}")
            task,build=assemble(folder,goal)
            write(folder/"qualified.json",dict(build=build,goal=goal,scores=scores,task=str(task)))
        finally:await browser.close()

if __name__=="__main__":
    rows=[json.loads(l) for l in (OUT/"ledger.jsonl").read_text(encoding="utf8").splitlines()]
    for row in rows:
        folder=OUT/row["id"]
        if row["status"]!="offline_playable" or not any(k.endswith("/c3runtime.js") for k in read(folder/"manifest.json")):continue
        target=folder/"native-test"
        if (target/"qualified.json").exists() or (target/"failed.json").exists():continue
        try:asyncio.run(check(row))
        except Exception as exc:write(target/"failed.json",dict(error=str(exc)[:500]))
        print(row["id"],flush=True)

