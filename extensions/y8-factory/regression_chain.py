"""Pinned source and GUI witnesses for the three regression cases."""
import argparse
import asyncio
import gzip
import json
from pathlib import Path
import sys
from chain import review
from near_miss import find_boundary

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/"build/y8-chain-v2/regression"
CUBE=ROOT/"build/y8-cube-one-turn/environment"
SOK=ROOT/"extensions/sokoban/environment"
TILES=ROOT/"build/y8-source-check/replay"
def settings(case):
    if case=="cube":
        witness=json.loads((ROOT/"extensions/y8-pilot/evidence/rubik_s_cube_3d/offline/search.json").read_text())["witness"]
        return CUBE/"game",CUBE/"referee/native.js",witness
    if case=="sokoban":
        return SOK/"game",SOK/"native.js",[["key_press",{"key":"Arrow"+k}] for k in "Right Down Down Right Right Up Right Down Down".split()]
    return TILES/"assets",TILES/"native.js",json.loads((TILES/"qualification.json").read_text())["witness"]

def trace(case):
    directory,_,_=settings(case)
    if case=="cube":
        path=next(directory.rglob("*.asm.code.unityweb"))
        files={path.relative_to(directory).as_posix()+"#gunzip.js":gzip.decompress(path.read_bytes())}
        anchors=["Ncf(","function cdf(","function Mcf("]
    elif case=="sokoban":
        files={f.relative_to(directory).as_posix():f.read_bytes() for f in directory.rglob("*.js") if "libs" not in f.parts}
        anchors=[]
    else:
        files={f.name:f.read_bytes() for f in directory.glob("*.js") if not f.name.startswith("jquery")}
        anchors=['[11,"score"]','"score",']
    goals={"cube":"Restore the scrambled cube in the playable round. Cite the actual entry into playable phase after scrambling.",
           "sokoban":"Finish the first level by putting every box on a target. Cite the branch that advances the level.",
           "2048":"Reach a current-round score of four on the 4x4 board."}
    report=review(files,"deepseek-flash",anchors=anchors,goal=goals[case])
    if case=="cube":
        from source_judge import sha
        report["compressed_build_sha256"]=sha(path.read_bytes())
    return report

async def replays(case):
    from browser_probe import Client,create_server,action_driver,async_playwright,seed_script
    from urllib.parse import urlsplit,unquote
    directory,reader,witness=settings(case)
    native=reader.read_text()
    def reward(s):
        if case=="cube":return int(s["phase"]==2 and s["solved"]==1 and len(s["faces"])==6 and all(v==9 for v in s["faces"].values()))
        if case=="sokoban":return int(s["levelId"]>1)
        return int(s["scene"]=="Game" and s["score"]>=4)
    async with async_playwright() as p:
        b=await p.chromium.launch(channel="chrome",args=["--use-angle=swiftshader","--enable-unsafe-swiftshader"])
        async def episode(actions):
            ctx=await b.new_context(viewport={"width":1100,"height":850},service_workers="block")
            async def local(route):
                u=urlsplit(route.request.url); f=(directory/unquote(u.path).lstrip("/")).resolve()
                if u.netloc=="127.0.0.1" and f.is_relative_to(directory) and f.is_file():return await route.fulfill(path=f)
                await route.abort()
            await ctx.route("**/*",local)
            try:
                pg=await ctx.new_page()
                if case=="2048":await pg.add_init_script(seed_script(17))
                await pg.goto("http://127.0.0.1/index.html")
                await pg.wait_for_function(native,timeout=90000)
                act=action_driver(pg)
                async def dispatch(tool,args):
                    await act(tool,args)
                    return await pg.screenshot(type="jpeg",quality=60)
                states=[await pg.evaluate(native)]
                async with Client(create_server(dispatch)) as client:
                    for action in actions+[["wait",{"ms":1200}]]:
                        out=await client.call_tool(*action)
                        if out.is_error:raise ValueError("GUI action failed")
                        states.append(await pg.evaluate(native))
                return dict(actions=actions,states=states,reward=reward(states[-1]))
            finally:await ctx.close()
        evidence={}
        evidence["empty"]=await episode([])
        _,evidence["near"],evidence["known"],evidence["repeat"]=await find_boundary(witness,episode,lambda trace:trace["reward"]==1)
        await b.close()
        return evidence
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("mode",choices=["source","replay"]);ap.add_argument("case",choices=["cube","sokoban","2048"]);a=ap.parse_args()
    folder=OUT/a.case;folder.mkdir(parents=True,exist_ok=True)
    result=trace(a.case) if a.mode=="source" else asyncio.run(replays(a.case))
    (folder/(a.mode+".json")).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print(a.case,result.get("status") or {k:v["reward"] for k,v in result.items()},flush=True)
