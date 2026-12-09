"""Exercise the project's actual FastMCP server through its client and capture returned images."""
import argparse
import asyncio
import base64
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse
from fastmcp import Client
from playwright.async_api import async_playwright

here = Path(__file__).resolve().parent
root = here.parents[1]
sys.path.insert(0,str(root))
from game_mcp import create_server
from environment.referee.gui import action_driver

selected = """rubik_s_cube_3d daily_sokoban unblock_cube_3d 3d_sokoban 2048 jewels_kingdom
happy_farm_crush_saga warrior_defends snake_rush_3d halloween_style_fit hero_tower_clash
tile_connect_puzzle word_connect_webgl block_sort animal_jigsaw_puzzle dot_connect_puzzle color_ball_sort
paint_swipe_3d moto_flip_race circle_jump_html5""".split()
async def probe(browser,row,plans,run):
    slug=row["slug"]
    dest=here/"evidence"/slug/run
    dest.mkdir(exist_ok=True,parents=True)
    ctx=await browser.new_context(viewport={"width":1100,"height":850}, ignore_https_errors=True)
    page=await ctx.new_page()
    log={"slug":slug,"entry":row["entry"],"requests_failed":[],"errors":[],"responses":[],"actions":[]}
    page.on("pageerror",lambda e:log["errors"].append(str(e)[:250]))
    page.on("requestfailed",lambda r:log["requests_failed"].append([r.url.split('?')[0][:200],r.failure]))
    page.on("response",lambda r:log["responses"].append([r.status,r.url.split('?')[0][:200]]))
    act=action_driver(page)
    async def dispatch(tool,args):
        await act(tool,args)
        return await page.screenshot(type="jpeg",quality=78,timeout=14000)
    try:
        try:
            await page.goto(row["entry"] or row["url"],wait_until="commit",timeout=24000)
        except Exception as e: log["navigation_error"]=str(e)[:240]
        await asyncio.sleep(8)
        async with Client(create_server(dispatch)) as client:
            actions=plans.get(slug,[["click",{"x":550,"y":425}],["key_press",{"key":"ArrowRight"}],["drag",{"x":520,"y":440,"end_x":620,"end_y":440}]])
            for i,(tool,args) in enumerate([["screenshot",{}],*actions,["wait",{"ms":1600}]]):
                result=await client.call_tool(tool,args)
                img=result.content[0]
                (dest/f"{i:02}.jpg").write_bytes(base64.b64decode(img.data))
                log["actions"].append([tool,args])
        log["body"]= (await page.locator("body").inner_text(timeout=3000))[:600]
    except Exception as e: log["probe_error"]=str(e)[:300]
    finally:
        (dest/"log.json").write_text(json.dumps(log,indent=2),encoding="utf8")
        await ctx.close()
    print(slug,len(log["actions"]),len(log["responses"]),log.get("navigation_error","")[:75],flush=True)
async def main(args):
    rows={r["slug"]:r for r in map(json.loads,(here/"inventory.jsonl").read_text(encoding="utf8").splitlines())}
    plans=json.loads(Path(args.plans).read_text()) if args.plans else {}
    proxy=os.environ.get("HTTPS_PROXY")
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path="C:/Program Files/Google/Chrome/Application/chrome.exe",proxy={"server":proxy} if proxy else None,args=["--enable-unsafe-swiftshader","--autoplay-policy=no-user-gesture-required"])
        lock=asyncio.Semaphore(3)
        async def one(slug):
            async with lock: await probe(browser,rows[slug],plans,args.run)
        await asyncio.gather(*(one(s) for s in (args.games or selected)))
        await browser.close()
if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--games",nargs="+")
    ap.add_argument("--plans")
    ap.add_argument("--run",default="first")
    asyncio.run(main(ap.parse_args()))
