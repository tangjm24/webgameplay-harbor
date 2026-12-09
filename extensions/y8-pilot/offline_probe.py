"""Replay same-origin GET assets from a fresh HAR in a new, disconnected browser context."""
import asyncio
import base64
import json
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from fastmcp import Client
from playwright.async_api import async_playwright
from probe import here,selected,create_server,action_driver

async def trial(browser,row,plan):
    slug=row["slug"]
    dest=here/"evidence"/slug/"offline-har"
    dest.mkdir(exist_ok=True,parents=True)
    entry=row.get("entry") or row["url"]
    u=urlsplit(entry)
    pattern=f"{u.scheme}://{u.netloc}/**"
    log=dict(entry=entry,actions=[],errors=[],blocked=[])
    with tempfile.TemporaryDirectory() as tmp:
        har=Path(tmp)/"assets.zip"
        live=await browser.new_context(ignore_https_errors=True,viewport={"width":1100,"height":850},service_workers="block",record_har_path=har,record_har_url_filter=pattern,record_har_mode="minimal")
        try:
            pg=await live.new_page()
            await pg.goto(entry,wait_until="commit",timeout=25000)
            await pg.wait_for_timeout(15000)
        except Exception as e:log["capture_error"]=str(e)[:180]
        finally:await live.close()
        offline=await browser.new_context(viewport={"width":1100,"height":850},service_workers="block")
        try:
            await offline.route_from_har(har,not_found="abort",update=False)
            pg=await offline.new_page()
            pg.on("requestfailed",lambda r:log["blocked"].append(r.url.split("?")[0][:180]))
            pg.on("pageerror",lambda e:log["errors"].append(str(e)[:160]))
            await pg.goto(entry,wait_until="commit",timeout=18000)
            await pg.wait_for_timeout(7000)
            act=action_driver(pg)
            async def dispatch(t,a):
                await act(t,a)
                return await pg.screenshot(type="jpeg",quality=78,timeout=16000)
            async with Client(create_server(dispatch)) as client:
                steps=[["screenshot",{}]]+[x for x in plan if x[0]!="wait"][:12]+[["wait",{"ms":1300}]]
                for i,(t,a) in enumerate(steps):
                    r=await client.call_tool(t,a)
                    (dest/f"{i:02}.jpg").write_bytes(base64.b64decode(r.content[0].data))
                    log["actions"].append([t,a])
        except Exception as e:log["error"]=str(e)[:220]
        finally:await offline.close()
    (dest/"log.json").write_text(json.dumps(log,indent=2))
    print(slug,len(log["actions"]),flush=True)
async def main():
    rows={r["slug"]:r for r in map(json.loads,(here/"inventory.jsonl").read_text(encoding="utf8").splitlines())}
    plans=json.loads((here/"followup.json").read_text())
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path="C:/Program Files/Google/Chrome/Application/chrome.exe",proxy={"server":os.environ["HTTPS_PROXY"]},args=["--enable-unsafe-swiftshader"])
        lock=asyncio.Semaphore(2)
        async def one(n):
            async with lock: await trial(browser,rows[n],plans[n])
        await asyncio.gather(*(one(n) for n in selected if n not in ("rubik_s_cube_3d","2048","paint_swipe_3d")))
        await browser.close()
if __name__=="__main__":asyncio.run(main())
