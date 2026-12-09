"""Capture a site's same-directory assets while playing through the existing GUI MCP, or replay offline."""
import asyncio,base64,hashlib,json,sys
from pathlib import Path
from urllib.parse import urlsplit,unquote,quote
from browser_probe import Client,create_server,action_driver,async_playwright
from runtime_observer import Observer
async def main(folder,base,official=None):
    assets=folder/"assets";assets.mkdir(parents=True,exist_ok=True)
    plan=json.loads((folder/"plan.json").read_text())
    async with async_playwright() as p:
        browser=await p.chromium.launch(channel="chrome",args=["--enable-unsafe-swiftshader"])
        ctx=await browser.new_context(viewport={"width":1100,"height":850},service_workers="block",ignore_https_errors=True)
        async def route(req):
            u=urlsplit(req.request.url)
            if u.netloc!="127.0.0.1":return await req.abort()
            name=unquote(u.path.lstrip("/")) or "index.html";f=(assets/name).resolve()
            if not f.is_relative_to(assets.resolve()):return await req.abort()
            if not f.exists():
                target=base+(quote(name,safe="/") if name!="index.html" else "?key=y8&value=default")
                proc=await asyncio.create_subprocess_exec("curl","--noproxy","*","-fsSL","--retry","1","--max-time","30",target,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
                data,_=await proc.communicate()
                if proc.returncode:return await req.fulfill(status=404,body="")
                f.parent.mkdir(exist_ok=True,parents=True);f.write_bytes(data)
            for role in ("baseline","success"):
                if plan[role]["file"]==name and hashlib.sha256(f.read_bytes()).hexdigest()!=plan[role]["sha256"]:raise RuntimeError("source mismatch")
            return await req.fulfill(path=f)
        if not official:await ctx.route("**/*",route)
        pg=await ctx.new_page();observer=Observer()
        await observer.install(pg,plan,base if official else "http://127.0.0.1/")
        await pg.goto(official or "http://127.0.0.1/index.html?key=y8&value=default",wait_until="domcontentloaded",timeout=90000)
        act=action_driver(pg)
        async def dispatch(tool,args):
            await act(tool,args)
            return await pg.screenshot(type="jpeg",quality=72)
        i=0;trace=[]
        async with Client(create_server(dispatch)) as client:
            while True:
                cmd=folder/"command.json"
                if not cmd.exists():await asyncio.sleep(.12);continue
                actions=json.loads(cmd.read_text(encoding="utf-8-sig"));cmd.unlink()
                for tool,args in actions:
                    result=await client.call_tool(tool,args)
                    (folder/"frame.jpg").write_bytes(base64.b64decode(result.content[0].data))
                    if tool!="screenshot":trace.append([tool,args])
                i+=1
                (folder/"trace.json").write_text(json.dumps(trace))
                (folder/"status.json").write_text(json.dumps(dict(seq=i,events=observer.events,errors=observer.errors)))
if __name__=="__main__":asyncio.run(main(Path(sys.argv[1]).resolve(),*sys.argv[2:]))
