"""Search the six visible row/column turns through the same public GUI tools."""
import asyncio
import base64
import itertools
import json
import sys
from urllib.parse import urlsplit
from fastmcp import Client
from playwright.async_api import async_playwright
from probe import here,root,action_driver,create_server

async def main():
    game=root/"build/y8-cube-one-turn/environment/game"
    native=(root/"environment/referee/native.js").read_text()
    dest=here/"evidence/rubik_s_cube_3d/offline"
    dest.mkdir(parents=True,exist_ok=True)
    async with async_playwright() as p:
        b=await p.chromium.launch(executable_path="C:/Program Files/Google/Chrome/Application/chrome.exe",args=["--use-angle=swiftshader","--enable-unsafe-swiftshader"])
        ctx=await b.new_context(viewport={"width":1100,"height":850})
        async def asset(route):
            u=urlsplit(route.request.url)
            f=game/u.path.lstrip("/")
            if u.netloc!="127.0.0.1" or not f.is_file():return await route.abort()
            await route.fulfill(path=f)
        await ctx.route("**/*",asset)
        pg=await ctx.new_page()
        await pg.goto("http://127.0.0.1/index.html")
        await pg.wait_for_function(native,timeout=70000)
        act=action_driver(pg)
        async def dispatch(t,a):
            await act(t,a)
            return await pg.screenshot(type="jpeg")
        async with Client(create_server(dispatch)) as c:
            actions=[]
            async def step(t,a):
                actions.append([t,a])
                r=await c.call_tool(t,a)
                return base64.b64decode(r.content[0].data)
            await step("screenshot",{})
            await step("wait",{"ms":2500})
            await step("click",{"x":850,"y":700})
            frame=await step("wait",{"ms":4000})
            (dest/"start.jpg").write_bytes(frame)
            initial=await pg.evaluate(native)
            print(initial,flush=True)
            if initial["phase"]!=1:raise RuntimeError("did not start")
            prefix=actions.copy()
            if len(sys.argv)>1:
                mode=sys.argv[1]
                if mode=="wrong":
                    await step("click_sequence",{"points":[{"x":451,"y":305,"after_ms":250},{"x":545,"y":305,"after_ms":1300}]})
                elif mode!="idle": raise ValueError(mode)
                await step("wait",{"ms":3000})
                state=await pg.evaluate(native)
                assert state["phase"]==1 and state["solved"]==0,state
                (dest/(mode+".json")).write_text(json.dumps(dict(actions=actions,state=state),indent=2))
                return
            xs=[451,545,639];ys=[305,403,500]
            from PIL import Image
            im=Image.open(dest/"start.jpg")
            if max(im.getpixel((550,245)))>185:ys=[435,497,551]
            for axis,i in itertools.product(["h","v"],range(3)):
                points=[(xs[0],ys[i]),(xs[1],ys[i])] if axis=="h" else [(xs[i],ys[0]),(xs[i],ys[1])]
                args={"points":[dict(x=x,y=y,after_ms=delay) for (x,y),delay in zip(points,[250,1300])]}
                for repeats in range(1,5):
                    frame=await step("click_sequence",args)
                    state=await pg.evaluate(native)
                    print(axis,i,repeats,state["phase"],flush=True)
                    if state["phase"]==2 and state["solved"]==1:
                        # Earlier groups comprised four matching turns, restoring the board.
                        witness=prefix+[["click_sequence",args]]*repeats
                        (dest/"solved.jpg").write_bytes(frame)
                        (dest/"search.json").write_text(json.dumps(dict(initial=initial,final=state,actions=actions,witness=witness),indent=2))
                        return
            raise RuntimeError("No visible turn solved this position")
if __name__=="__main__":asyncio.run(main())
