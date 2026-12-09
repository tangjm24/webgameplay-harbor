"""Check deterministic cold starts and GUI witnesses against the private Construct 2 state."""
import asyncio
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit
from fastmcp import Client
from playwright.async_api import async_playwright
from probe import here,root,action_driver,create_server

native = """() => {
 const rt=window.cr_getC2Runtime?.();
 if(!rt?.running_layout || rt.running_layout.name==='Loader') return null;
 const score=rt.getEventVariableByName('score',null);
 if(!score) return null;
 return {layout:rt.running_layout.name,score:score.getValue()};
}"""
rng="""{ let state=17; Math.random=()=>((state=(Math.imul(1664525,state)+1013904223)>>>0)/4294967296); }"""
async def main():
    game=root/"build/y8-2048/environment/game"
    dest=here/"evidence/2048/offline"
    dest.mkdir(parents=True,exist_ok=True)
    async with async_playwright() as p:
        b=await p.chromium.launch(executable_path="C:/Program Files/Google/Chrome/Application/chrome.exe")
        for case in ("empty","idle","wrong","known","repeat"):
            ctx=await b.new_context(viewport={"width":1100,"height":850},service_workers="block")
            async def asset(route):
                u=urlsplit(route.request.url)
                if u.netloc!="127.0.0.1":return await route.abort()
                f=game/u.path.lstrip("/")
                if not f.is_file():return await route.fulfill(status=404,body="")
                await route.fulfill(path=f)
            await ctx.route("**/*",asset)
            pg=await ctx.new_page()
            await pg.add_init_script(rng)
            await pg.goto("http://127.0.0.1/index.html",wait_until="domcontentloaded")
            await pg.wait_for_timeout(3000)
            act=action_driver(pg)
            async def dispatch(t,a):
                await act(t,a)
                return await pg.screenshot(type="jpeg")
            actions=[];states=[]
            async with Client(create_server(dispatch)) as client:
                plan=[["screenshot",{}]]
                if case!="empty": plan += [["click",{"x":550,"y":645}],["click",{"x":550,"y":622}],["wait",{"ms":1800}]]
                if case=="wrong":plan += [["key_press",{"key":"Escape"}]]
                if case in ("known","repeat"):
                    for key in ["ArrowLeft","ArrowDown","ArrowRight","ArrowUp"]*4:
                        plan.append(["key_press",{"key":key}])
                for t,a in plan:
                    await client.call_tool(t,a)
                    actions.append([t,a])
                    state=await pg.evaluate(native)
                    states.append(state)
                    if state and state["score"]>=8:break
            await pg.screenshot(path=dest/(case+".jpg"))
            (dest/(case+".json")).write_text(json.dumps(dict(actions=actions,states=states),indent=2))
            print(case,states[0],states[-1],flush=True)
            await ctx.close()
        await b.close()
if __name__=="__main__":asyncio.run(main())
