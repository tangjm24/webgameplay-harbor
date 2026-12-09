"""Recheck Unity exports whose streamed binary payloads were missing from browser HARs."""
import asyncio
import base64
import json
import tempfile
import sys
import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from fastmcp import Client
from playwright.async_api import async_playwright
from probe import here,action_driver,create_server

async def recheck(browser,row,plan):
    slug=row["slug"]; dest=here/"evidence"/slug/"offline-binary"
    dest.mkdir(exist_ok=True,parents=True)
    entry=row["entry"]
    prefix=entry.split("?")[0].rstrip("/")+"/"
    files=set()
    for run in ["first","targeted","followup"]:
        log=json.loads((dest.parent/run/"log.json").read_text())
        files.update(u for status,u in log["responses"] if status==200 and u.startswith(prefix) and not u.endswith(".php"))
    report=dict(resources={},actions=[],errors=[],blocked=[])
    with tempfile.TemporaryDirectory() as tmp:
        data={}
        async def get(url):
            name=url[len(prefix):] or "index.html"
            f=Path(tmp)/name
            if not f.resolve().is_relative_to(Path(tmp).resolve()):return
            f.parent.mkdir(parents=True,exist_ok=True)
            encoding=[] if name.endswith(".br") else ["--compressed"]
            proc=await asyncio.create_subprocess_exec("curl.exe",*encoding,"-fsSL","--max-time","75","--retry","2","--retry-all-errors",prefix+name,"-o",str(f),stderr=asyncio.subprocess.DEVNULL)
            code=await proc.wait()
            if code or not f.exists():report["errors"].append("download "+name);return
            report["resources"][name]=f.stat().st_size
            data[url.rstrip("/")]=f
        ordered=sorted(files)
        for i in range(0,len(ordered),4):await asyncio.gather(*(get(u) for u in ordered[i:i+4]))
        class AssetHandler(SimpleHTTPRequestHandler):
            def log_message(self,*args):pass
            def guess_type(self,path):
                name=str(path).removesuffix(".br")
                if name.endswith(".wasm"):return "application/wasm"
                return super().guess_type(name)
            def end_headers(self):
                if self.path.split("?")[0].endswith(".br"):
                    f=Path(self.translate_path(self.path))
                    if f.is_file():
                        with f.open("rb") as stream:head=stream.read(80).lstrip()
                        if not head.startswith((b"\x00asm",b"UnityWebData",b"var ",b"function",b"//",b"(()=>",b"let ",b"const ",b"/*")):self.send_header("Content-Encoding","br")
                super().end_headers()
        server=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(AssetHandler,directory=tmp))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        origin=f"http://127.0.0.1:{server.server_port}"
        ctx=await browser.new_context(viewport={"width":1100,"height":850},service_workers="block")
        try:
            async def route_asset(route):
                url=route.request.url.split("?")[0].rstrip("/")
                if not url.startswith(origin+"/"):
                    report["blocked"].append(url[:220])
                    return await route.abort()
                await route.continue_()
            await ctx.route("**/*",route_asset)
            pg=await ctx.new_page()
            pg.on("pageerror",lambda e:report["errors"].append(str(e)[:180]))
            await pg.goto(origin+"/index.html",wait_until="domcontentloaded",timeout=30000)
            act=action_driver(pg)
            async def dispatch(t,a):
                await act(t,a);return await pg.screenshot(type="jpeg",quality=76,timeout=20000)
            async with Client(create_server(dispatch)) as client:
                seq=[["wait",{"ms":5000}]]*3
                seq += [x for x in plan if x[0]!="wait"][:8]
                seq += [["wait",{"ms":1200}]]
                for i,(t,a) in enumerate(seq):
                    r=await client.call_tool(t,a); report["actions"].append([t,a])
                    (dest/f"{i:02}.jpg").write_bytes(base64.b64decode(r.content[0].data))
        except Exception as e:report["errors"].append(str(e)[:200])
        finally:
            server.shutdown()
            server.server_close()
            await ctx.close()
    (dest/"log.json").write_text(json.dumps(report,indent=2))
    print(slug,len(report["actions"]),report["errors"][:1],flush=True)
async def main():
    from probe import selected
    rows=[r for r in map(json.loads,(here/"inventory.jsonl").read_text(encoding="utf8").splitlines()) if r["slug"] in selected and r["entry"] and "/unity_webgl/" in r["entry"] and r["slug"]!="paint_swipe_3d"]
    plans=json.loads((here/"followup.json").read_text())
    if sys.argv[1:]:rows=[r for r in rows if r["slug"] in sys.argv[1:]]
    lock=asyncio.Semaphore(2)
    async with async_playwright() as p:
        b=await p.chromium.launch(executable_path="C:/Program Files/Google/Chrome/Application/chrome.exe",args=["--use-angle=swiftshader","--enable-unsafe-swiftshader"])
        async def one(r):
            log=here/"evidence"/r["slug"]/"offline-binary/log.json"
            if log.exists() and not any(e.startswith("download ") for e in json.loads(log.read_text())["errors"]):return
            async with lock:await recheck(b,r,plans[r["slug"]])
        await asyncio.gather(*(one(r) for r in rows))
        await b.close()
if __name__=="__main__":asyncio.run(main())
