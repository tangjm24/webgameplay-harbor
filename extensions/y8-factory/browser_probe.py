"""Capture a candidate build, then search and replay inputs in fresh local-only sessions."""
import asyncio
import json
from pathlib import Path
import sys
from urllib.parse import unquote,urlsplit
import os
import base64
import re
import time
import math
from fastmcp import Client
from playwright.async_api import async_playwright
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT))
from game_mcp import create_server
from environment.referee.gui import action_driver
from grade import reward
from protocol import seed_script
from near_miss import find_boundary

def click(x,y):return ["click",{"x":x,"y":y}]
KEYS=[["key_press",{"key":key}] for key in ["ArrowLeft","ArrowDown","ArrowRight","ArrowUp"]*3]
async def run(folder):
    settings=json.loads((folder/"candidate.json").read_text(encoding="utf8"))
    NATIVE=(folder/"native.js").read_text(encoding="utf8")
    entry=settings["entry"]
    source=urlsplit(entry)
    prefix=source.path.rsplit("/",1)[0]+"/"
    game=folder/"assets"
    game.mkdir(exist_ok=True)
    evidence={}
    async with async_playwright() as p:
        options={"args":["--enable-unsafe-swiftshader"]}
        if os.environ.get("Y8_CHROME"):options["executable_path"]=os.environ["Y8_CHROME"]
        elif Path("C:/Program Files/Google/Chrome/Application/chrome.exe").exists():options["channel"]="chrome"
        browser=await p.chromium.launch(**options)
        if not (folder/"capture.ok").exists():
            ctx=await browser.new_context(ignore_https_errors=True,service_workers="block",proxy={"server":os.environ["HTTPS_PROXY"]} if os.environ.get("HTTPS_PROXY") else None)
            pg=await ctx.new_page()
            pending=[]
            failures=[]
            async def capture(response):
                u=urlsplit(response.url)
                if u.netloc!=source.netloc or not u.path.startswith(prefix) or response.status!=200 or response.request.method!="GET":return
                local=unquote(u.path[len(prefix):]) or "index.html"
                if response.request.resource_type=="document" and pg.main_frame==response.frame:local="index.html"
                path=(game/local).resolve()
                if not path.is_relative_to(game.resolve()) or not path.name:return
                try:
                    data=await response.body()
                    if not data:return
                    if path.exists() and path.read_bytes()!=data:raise ValueError("same local path with different bytes")
                    path.parent.mkdir(exist_ok=True,parents=True)
                    path.write_bytes(data)
                except Exception as exc:failures.append(str(exc)[:160])
            pg.on("response",lambda response:pending.append(asyncio.create_task(capture(response))))
            await pg.goto(entry,wait_until="domcontentloaded",timeout=40000)
            await pg.wait_for_timeout(10000)
            await asyncio.gather(*pending)
            await ctx.close()
            if failures:raise RuntimeError("capture incomplete: "+str(failures[:2]))
            (folder/"capture.ok").touch()
        from source_judge import verify_assets
        verify_assets(json.loads((folder/"source-review.json").read_text(encoding="utf8")),game)
        async def episode(actions,*,seek=False,discover_start=False,seed=None):
            ctx=await browser.new_context(viewport={"width":1100,"height":850},service_workers="block")
            try:
                async def route(req):
                    u=urlsplit(req.request.url)
                    f=(game/unquote(u.path).lstrip("/")).resolve()
                    if u.netloc=="127.0.0.1" and f.is_relative_to(game.resolve()) and f.is_file():
                        return await req.fulfill(path=f)
                    return await req.abort()
                await ctx.route("**/*",route)
                pg=await ctx.new_page()
                await pg.add_init_script(seed_script(settings.get("seed",17) if seed is None else seed))
                await pg.goto("http://127.0.0.1/index.html",wait_until="domcontentloaded")
                await pg.wait_for_function(NATIVE,timeout=16000)
                act=action_driver(pg)
                async def dispatch(t,a):
                    await act(t,a)
                    return await pg.screenshot(type="jpeg",quality=65)
                states=[await pg.evaluate(NATIVE)]
                used=[]
                started=time.monotonic()
                async with Client(create_server(dispatch)) as client:
                    if discover_start:
                        from rapidocr_onnxruntime import RapidOCR
                        ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=2)
                        for _ in range(4):
                            response=await client.call_tool("screenshot",{})
                            boxes,_=ocr(base64.b64decode(response.content[0].data))
                            choices=[]
                            for box,label,confidence in boxes or []:
                                label=" ".join(re.findall("[a-z]+",label.lower()))
                                if label in ("play","start game","start","continue","play as guest","new game","begin") and confidence>=0.6:
                                    choices.append((sum(p[1] for p in box)/4,sum(p[0] for p in box)/4))
                            if not choices:break
                            y,x=max(choices)
                            action=click(round(x),round(y))
                            await client.call_tool(*action)
                            used.append(action)
                            await client.call_tool("wait",{"ms":950})
                            used.append(["wait",{"ms":950}])
                            state=await pg.evaluate(NATIVE)
                            if state and state["scene"]!=states[0]["scene"]:break
                        return {"actions":used}
                    for t,a in actions:
                        await client.call_tool(t,a)
                        used.append([t,a])
                        s=await pg.evaluate(NATIVE)
                        states.append(s)
                        if seek and s and not any(word in s["scene"].lower() for word in ["menu","title","loader"]) and s["score"]>states[0]["score"]:break
                return {"actions":used,"states":states,"elapsed_seconds":time.monotonic()-started}
            finally:await ctx.close()
        evidence["empty"]=await episode([])
        # Search uniformly across games. Each prefix is also tested alone as an idle baseline.
        menu=(await episode([],discover_start=True))["actions"]
        menus=[menu,[]] if menu else [[]]
        controls=[KEYS,[click(x,y) for x in (330,550,770) for y in (300,425,550)]]
        for menu in menus:
            start=menu+[["wait",{"ms":1800}]]
            for play in controls:
                trace=await episode(start+play,seek=True)
                state=trace["states"][-1]
                if not state or state["score"]<=evidence["empty"]["states"][-1]["score"] or len(trace["actions"])<=len(start):continue
                goal={"engine":state["engine"],"scene":state["scene"],"threshold":state["score"]}
                duration=math.ceil(max(5,trace["elapsed_seconds"]))
                idle=start+[["wait",{"ms":5000}]]*((duration+4)//5)
                try:
                    witness,near,known,repeat=await find_boundary(trace["actions"],episode,lambda rec:reward(rec["states"][-1],goal)==1)
                except ValueError:
                    continue
                evidence.update(idle=await episode(idle),wrong=await episode(start+[["key_press",{"key":"Escape"}]]),
                                near=near,known=known,repeat=repeat)
                checks={}
                for kind,record in evidence.items():
                    states=record["states"]
                    checks[kind]=max(reward(s,goal) for s in states) if kind in ("empty","idle","wrong","near") else reward(states[-1],goal)
                if evidence["idle"]["states"][-1]["scene"]==goal["scene"] and checks=={"empty":0,"idle":0,"wrong":0,"near":0,"known":1,"repeat":1}:
                    other_seed=settings.get("seed",17)^0x85ebca6b
                    other=await episode(witness,seed=other_seed)
                    transfer={"seed":other_seed,"reward":reward(other["states"][-1],goal),"terminal":other["states"][-1]}
                    return dict(status="verified",goal=goal,witness=witness,checks=checks,evidence=evidence,blind_transfer=transfer)
        return dict(status="no_reproducible_witness",evidence=evidence)

if __name__=="__main__":
    folder=Path(sys.argv[1])
    try:result=asyncio.run(run(folder))
    except Exception as error:result={"status":"probe_error","error":str(error)[:500]}
    (folder/"qualification.json").write_text(json.dumps(result,indent=2))

