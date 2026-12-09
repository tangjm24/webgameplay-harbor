"""Collect terminal-screen leads, then have a source reviewer verify each lead independently."""
import asyncio
import base64
import hashlib
import re
import os
import json
import sys
from browser_probe import Client,action_driver,async_playwright,create_server
from offline_screen import action
from flash_frames import inspect_frames
from unity_cache import serve
from unity_flash import CAP,OUT,ask,disassemble,prepare,read,save

PROMPT="""These are consecutive frames from a real offline game. Identify whether the LAST frame is still gameplay, clearly level success, clearly failure, or a round-result score screen. Return JSON {state:gameplay|win|loss|score_result|unknown,visible_text:[literal labels],delta,source_leads:[concepts],uncertainty}. A HUD score, menu, pause or visually static game alone is insufficient to call a round over. If the panel explicitly says Completed or Victory, report win even when a score is displayed. Distinguish current score from best score. For source_leads give the relevant trigger, progress value and persistence to investigate. Describe visible evidence and do not assert a universal absence of win states."""

def proposed_action(review):
    source=review.get("proposed_action") or review.get("gui_action") or review.get("action")
    if isinstance(source,dict):
        candidate=dict(source)
        candidate["action"]=source.get("tool") or source.get("type") or source.get("action")
    else:candidate=dict(review)
    coords=[k for k in ("x","y","end_x","end_y") if candidate.get(k) is not None]
    if coords and max(float(candidate[k]) for k in coords)>1:
        for k in coords:candidate[k]=float(candidate[k])/1000
    return action(candidate),candidate

async def observe(slug, active_steps=None):
    if active_steps is None:active_steps=20 if os.environ.get("Y8_TERMINAL_ACTIVE")=="1" else 0
    d=OUT/slug/"terminal-review";d.mkdir(exist_ok=True)
    manifest=read(CAP/slug/"manifest.json");old=read(CAP/slug/"result.json")
    cfg=d/"cache.json"
    save(cfg,dict(entry=next(iter(manifest)),bindings={u:dict(file=v["path"],mime=v["type"]) for u,v in manifest.items()}))
    async with async_playwright() as pw:
        b=await pw.chromium.launch(channel="chrome",args=["--enable-unsafe-swiftshader"])
        ctx=await b.new_context(viewport={"width":1100,"height":850},service_workers="block")
        await serve(ctx,CAP/"assets",cfg)
        page=await ctx.new_page();await page.goto("http://127.0.0.1/index.html?key=y8&value=default",wait_until="commit")
        driver=action_driver(page)
        async def act(t,a):
            await driver(t,a);return await page.screenshot(type="jpeg",quality=78)
        async with Client(create_server(act)) as client:
            actions=[];frames=[];decisions=[]
            async def step(t,a):
                reply=await client.call_tool(t,a)
                actions.append([t,a]);return base64.b64decode(reply.content[0].data)
            await step("wait",{"ms":5000})
            for t,a in old["prefix"]:await step(t,a)
            for i in range(1 if os.environ.get("Y8_TERMINAL_ACTIVE_ONLY")=="1" else 7):
                if i==1:await step(*old["action"])
                if i>1:
                    for _ in range(2):await step("wait",{"ms":5000})
                f=d/f"frame-{i}.jpg";f.write_bytes(await step("screenshot",{}));frames.append(f)
                review=await asyncio.to_thread(inspect_frames,PROMPT,frames[-3:])
                decisions.append(dict(frame=f.name,sha256=hashlib.sha256(f.read_bytes()).hexdigest(),review=review))
                save(d/"observations.json",dict(actions=actions,decisions=decisions))
                if i>0 and review["state"] in ("win","loss","score_result"):break
            if decisions[-1]["review"]["state"] not in ("win","loss","score_result") and active_steps>0:
                # A timer can start only after the first meaningful gameplay event.
                await page.reload(wait_until="commit")
                await step("wait",{"ms":5000})
                for t,a in old["prefix"]:await step(t,a)
                meta=next(row["metadata"] for line in (OUT.parents[1]/"build/y8-factory-run/ledger.jsonl").read_text(encoding="utf8").splitlines() if (row:=json.loads(line))["id"]==slug)
                for i in range(active_steps):
                    frame=d/f"active-{i}.jpg";frame.write_bytes(await step("screenshot",{}))
                    prompt=PROMPT.replace("uncertainty}","uncertainty,action:click|drag|key_press|wait,x:0..1,y:0..1,end_x:0..1,end_y:0..1,key,repeat,gap_ms}")+" To reach a real terminal panel, first play effectively and earn points. If still playing, propose a GUI action (click/drag/key_press/wait), normalized x,y,end_x,end_y, or key. For repeated taps set repeat from 1 to 10, gap_ms 0 to 1000. Play using these catalog controls: "+str(meta["controls"])+" Goal: "+str(meta["description"])+" Recent changes: "+str([r["review"].get("delta","") for r in decisions[-3:]])
                    v=await asyncio.to_thread(inspect_frames,prompt,[frame])
                    decisions.append(dict(frame=frame.name,sha256=hashlib.sha256(frame.read_bytes()).hexdigest(),review=v))
                    save(d/"observations.json",dict(actions=actions,decisions=decisions))
                    if v["state"] in ("win","loss","score_result"):break
                    move,candidate=proposed_action(v)
                    if move and move[0]=="click" and int(candidate.get("repeat") or 1)>1:
                        args=dict(**move[1],after_ms=min(1000,max(0,int(candidate.get("gap_ms") or 200))))
                        await step("click_sequence",dict(points=[args]*min(10,int(candidate["repeat"]))))
                    elif move:await step(*move)
                    else:await step("wait",{"ms":3500})
        await b.close()
    return decisions

def review(slug,observations):
    folder,wasm,methods,bodies,symbols=prepare(slug)
    d=folder/"terminal-review"
    names=[n for n in methods if not re.match(r"(Unity|System|Microsoft|DG\\.|TMPro|Google|Mono\\.)",n) and re.search(r"\$\$.*(GameOver|EndPanel|TimeUp|TimeOut|EndGame|GameEnd|Score|Victory|GameWin|LevelComplete)",n,re.I)]
    scene_path=folder/"scene-leads.json"
    scene=read(scene_path)["labels"] if scene_path.exists() else {}
    normalize=lambda s:re.sub(r"[^a-z0-9]","",s.lower())
    labels={normalize(item["name"]) for matches in scene.values() for item in matches}
    related=[n for n in methods if normalize(n.split("$$")[0].split(".")[-1]) in labels]
    names=list(dict.fromkeys(related+names))
    selection=ask(d,"terminal-select","Using the visual leads ONLY as hypotheses, choose up to 12 exact game methods to inspect for termination, current-round score, reset and comparison versus best. Return {methods:[names]}.",dict(observations=observations,scene_object_labels=scene,metadata=names[:1200]))
    picked=[n for n in selection.get("methods",[]) if n in names][:12]
    code=disassemble(folder,wasm,methods,bodies,picked)
    owners={n.split("$$")[0] for n in code};fields={}
    dump=(folder/"dump.cs").read_text(encoding="utf-8-sig")
    for owner in owners:
        match=re.search(r"(?m)^.*\b(?:class|struct) "+re.escape(owner.split(".")[-1])+r"(?=[\s:])[^\n]*\n\{",dump)
        if match:fields[owner]=dump[match.end():match.end()+2200].split("// Methods")[0]
    result=ask(d,"terminal-source","What does the code actually establish about the terminal path and displayed current vs personal best? Cite real offsets, fields and calls. A screenshot and method name alone prove no reward. Return {kind:level_win|stage_unlock|scored_round|loss_only|multiple|unresolved,established:[facts],missing:[facts],next_methods:[names]}. Never infer game-wide absence of wins.",dict(observations=observations,fields=fields,code={n:ls[:260] for n,ls in code.items()}))
    print(slug,observations[-1]["review"]["state"],result["kind"],flush=True)
if __name__=="__main__":
    for slug in sys.argv[1:]:review(slug,asyncio.run(observe(slug)))

