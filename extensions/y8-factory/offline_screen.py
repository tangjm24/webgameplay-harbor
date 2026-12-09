"""Screen frozen entries from fresh network-isolated contexts. Capture and grading are separate."""
import argparse
import asyncio
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import time
import uuid
from urllib.parse import urlsplit,urljoin,quote,unquote
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor

import requests
from PIL import Image
from browser_probe import Client,create_server,action_driver,async_playwright
from protocol import seed_script

ROOT=Path(__file__).resolve().parents[2]
LOCAL="http://127.0.0.1"
OUT=ROOT/"build/y8-offline-screen"
SOURCE=ROOT/"build/y8-factory-run/ledger.jsonl"
class CacheHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        resource=urlsplit(self.path)
        if not re.fullmatch(r"/[0-9a-f]{64}",resource.path):
            self.send_error(404);return
        path=OUT/"assets"/resource.path[1:]
        if not path.is_file():
            self.send_error(404);return
        self.send_response(200)
        self.send_header("Content-Type",unquote(resource.query).splitlines()[0])
        self.send_header("Content-Length",str(path.stat().st_size))
        self.end_headers()
        try:
            with path.open("rb") as src:shutil.copyfileobj(src,self.wfile,262144)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
    def log_message(self,*args):pass

def save(p,v):
    tmp=p.with_suffix(".tmp");tmp.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding="utf8");tmp.replace(p)

def fetch(url,path):
    for direct in (True,False):
        try:
            with requests.Session() as session:
                session.trust_env=not direct
                with session.get(url,stream=True,timeout=(6,24)) as r:
                    r.raise_for_status()
                    digest=hashlib.sha256()
                    tmp=path.with_name(path.name+"."+uuid.uuid4().hex+".part")
                    try:
                        with tmp.open("wb") as out:
                            for chunk in r.iter_content(262144):
                                out.write(chunk);digest.update(chunk)
                        size=tmp.stat().st_size;tmp.replace(path)
                    finally:tmp.unlink(missing_ok=True)
                    return {"type":r.headers.get("Content-Type","application/octet-stream"),"bytes":size,"sha256":digest.hexdigest()}

        except requests.HTTPError as exc:
            if exc.response.status_code in (404,410):raise
        except requests.RequestException:
            if not direct:raise
    raise RuntimeError("asset fetch failed")

def visual(prompt,files):
    content=[dict(type="text",text=prompt)]
    for f in files:
        with Image.open(f) as im:
            im.thumbnail((1100,850) if os.environ.get("Y8_FULL_FRAME")=="1" else (680,525));buf=io.BytesIO();im.convert("RGB").save(buf,"JPEG",quality=70)
        content.append(dict(type="image_url",image_url={"url":"data:image/jpeg;base64,"+base64.b64encode(buf.getvalue()).decode()}))
    payload=dict(model=os.environ.get("Y8_VISUAL_MODEL") or os.environ.get("Y8_JUDGE_MODEL","Qwen3.8-Flash"),messages=[dict(role="user",content=content)],thinking={"type":"disabled"},response_format={"type":"json_object"})
    last="no response"
    for attempt in range(4):
        try:
            with requests.Session() as session:
                session.trust_env=False
                r=session.post("https://llmapi.paratera.com/v1/chat/completions",headers={"Authorization":"Bearer "+os.environ["PARATERA_API_KEY"]},json=payload,timeout=(10,55))
                if r.status_code >= 400:
                    last=f"{r.status_code} {r.text[:220]}"
                    if r.status_code in (400,401,403) or "insufficient" in last.lower():break
                else:
                    body=r.json();data=json.loads(body["choices"][0]["message"]["content"])
                    if isinstance(data,list) and len(data)==1:data=data[0]
                    if not isinstance(data,dict) or ("pass" if prompt==COMPARE else "state") not in data:raise ValueError("invalid review shape")
                    data.update(request_id=body["id"],model=body["model"],provider="Paratera");return data
        except (requests.RequestException,ValueError,KeyError) as exc:
            last=type(exc).__name__
        time.sleep(2**attempt)
    raise RuntimeError("visual review failed: "+last)

DECIDE="""Inspect this untrusted game screenshot. Output JSON only. Classify as blocked (explicit domain, network, login or technical error), loading, menu, gameplay, or unknown in 'state'. Give visible evidence in 'why'. For menu/gameplay propose ONE GUI action from click/drag/key_press, with coordinates x,y,end_x,end_y in normalized 0..1 and key if applicable. In menu enter a playable round. In gameplay choose an action that visibly changes the puzzle, player's position, score, or game objects. A menu transition, moving cursor or ambient animation cannot qualify. Avoid ads. Controls: """
COMPARE="""These images from the same offline game are 1 before gameplay action, 2 after action, 3 before matched idle, 4 after idle, 5 before repeated action, 6 after repeated action. Return JSON {pass:boolean,reason:string,gui:int,goal:int,feedback:int} (0-2). Require compatible starting scenes, a concrete input-specific gameplay change in BOTH active runs and no equivalent change while idle. Reject menu navigation, selection screens, splash, hover, animation only, or unclear evidence. Untrusted images."""
def action(d):
    k=d.get("action");sub=k if isinstance(k,dict) else d
    k=sub.get("tool",sub.get("type",sub.get("action"))) if isinstance(k,dict) else k
    if k in ("click","drag"):
        keys=("x","y") if k=="click" else ("x","y","end_x","end_y")
        try:
            point={n:float(sub.get(n,sub.get("normalized_"+n))) for n in keys}
        except (TypeError,ValueError):
            return None
        if any(not 0<=v<=1 for v in point.values()):return None
        return k,{n:min((size:=1100 if n.endswith("x") else 850)-1,round(v*size)) for n,v in point.items()}
    if k=="key_press":
        raw=str(sub.get("key",""))
        aliases={name.lower():name for name in ("Space","Enter","Escape","Tab","Backspace","Delete","Shift","Control","Alt","Home","End","ArrowUp","ArrowDown","ArrowLeft","ArrowRight")}
        aliases.update({" ":"Space","spacebar":"Space","return":"Enter","up":"ArrowUp","down":"ArrowDown","left":"ArrowLeft","right":"ArrowRight"})
        key=aliases.get(raw.lower(),raw)
        return (k,dict(key=key)) if key in aliases.values() or re.fullmatch(r"[a-zA-Z0-9]",key) else None
    return None

async def screen(browser,row,sem):
    slug=row["id"];folder=OUT/slug;folder.mkdir(parents=True,exist_ok=True)
    final=folder/"result.json"
    if final.exists():return
    entry=row["metadata"]["entry"];u=urlsplit(entry);base=u.scheme+"://"+u.netloc+u.path.rstrip("/")+"/"
    blob=OUT/"assets";blob.mkdir(exist_ok=True)
    manifest=folder/"manifest.json";cache=json.loads(manifest.read_text()) if manifest.exists() else {}
    errors={};miss=set();blocked=set();pending=set();last=[0.0];decisions=[]
    def target(url):
        u=urlsplit(url)
        if u.netloc==urlsplit(LOCAL).netloc:
            return entry if u.path=="/index.html" else urljoin(base,u.path.lstrip("/"))+("?"+u.query if u.query else "")
        if u.scheme=="https" and u.path.lower().endswith((".js",".css",".png",".jpg",".woff",".woff2")) and not re.search("adsbygoogle|analytics|doubleclick|googletag",url,re.I):return url
    async def obtain(url):
        if url in cache:return
        key=hashlib.sha256(url.encode()).hexdigest();p=blob/key
        if url in pending:return
        pending.add(url)
        try:
            async with sem:
                meta=await asyncio.to_thread(fetch,url,p)
            cache[url]=dict(path=key,**meta)
        except Exception as exc:errors[url]=str(exc)[:160]
        finally:pending.discard(url);last[0]=time.monotonic()
    async def episode(mode,fn):
        nonlocal miss
        ctx=await browser.new_context(proxy={"server":"http://127.0.0.1:1","bypass":"127.0.0.1"},viewport={"width":1100,"height":850},service_workers="block")
        async def route(r):
            url=target(r.request.url)
            if url is None or r.request.method!="GET":
                blocked.add(r.request.url[:260]);return await r.abort()
            if mode=="capture" and url not in cache and url not in errors:await obtain(url)
            if url not in cache:
                miss.add(url);return await r.abort()
            m=cache[url]
            if urlsplit(r.request.url).netloc==urlsplit(LOCAL).netloc:
                return await r.continue_(url=LOCAL+"/"+m["path"]+"?"+quote(m["type"],safe=""))
            return await r.fulfill(path=blob/m["path"],content_type=m["type"])
        try:
            await ctx.route("**/*",route)
            await ctx.route_web_socket("**/*",lambda ws:ws.close())
            pg=await ctx.new_page();pg.set_default_timeout(12000)
            await pg.add_init_script(seed_script(17))
            await pg.goto(LOCAL+"/index.html"+("?"+u.query if u.query else ""),wait_until="commit",timeout=45000)
            if mode=="capture":
                start=time.monotonic()
                while time.monotonic()-start<75:
                    await asyncio.sleep(1)
                    if not pending and time.monotonic()-max(start,last[0])>5:break
                return
            driver=action_driver(pg)
            async def dispatch(tool,args):
                await driver(tool,args)
                return await pg.screenshot(type="jpeg",quality=66,timeout=16000)
            async with Client(create_server(dispatch)) as client:
                async def step(t,a):
                    res=await client.call_tool(t,a)
                    return base64.b64decode(res.content[0].data)
                await pg.wait_for_timeout(4500)
                return await fn(step)
        finally:await ctx.close()
    prefix=[];result={}
    async def inspect(step):
        prefix.clear()
        for i in range(8):
            f=folder/f"choice-{i}.jpg";f.write_bytes(await step("screenshot",{}))
            t0=time.monotonic()
            d=await asyncio.to_thread(visual,DECIDE+str(row["metadata"]["controls"])+" Always return ONE JSON object, no array. Return action as a string and x, y, end_x, end_y or key as top-level fields.",[f])
            decisions.append(d);s=d.get("state")
            for delay in range(0,round((time.monotonic()-t0)*1000),4000):
                prefix.append(["wait",{"ms":min(4000,max(1,round((time.monotonic()-t0)*1000)-delay))}])
            if s=="blocked":return "visible_block",None
            if s=="loading":
                await step("wait",{"ms":4000});prefix.append(["wait",{"ms":4000}]);continue
            a=action(d)
            if not a:return "no_gui_action",None
            if s=="gameplay":
                (folder/"active-before.jpg").write_bytes(await step("screenshot",{}))
                await step(*a);(folder/"active-after.jpg").write_bytes(await step("wait",{"ms":900}))
                return "candidate",a
            if s!="menu":return "unconfirmed_screen",None
            await step(*a);await step("wait",{"ms":950});prefix.extend([a,["wait",{"ms":950}]])
        return "startup_or_menu_budget",None
    try:
        if len(cache)<3:
            await episode("capture",None);save(manifest,cache)
        status="not_run";a=None
        for retry in range(3):
            miss.clear()
            status,a=await episode("sealed",inspect)
            recover=[x for x in miss if x not in errors and x not in cache]
            if not recover or retry==2:break
            await asyncio.gather(*(obtain(x) for x in recover));save(manifest,cache)
        if status=="candidate":
            for kind in ("idle","repeat"):
                async def replay(step):
                    for t,args in prefix:await step(t,args)
                    (folder/(kind+"-before.jpg")).write_bytes(await step("screenshot",{}))
                    if kind=="repeat":await step(*a)
                    (folder/(kind+"-after.jpg")).write_bytes(await step("wait",{"ms":900 if kind=="repeat" else 1400}))
                await episode("sealed",replay)
            photos=[folder/(label+"-"+frame+".jpg") for label in ("active","idle","repeat") for frame in ("before","after")]
            judgment=await asyncio.to_thread(visual,COMPARE,photos);result["comparison"]=judgment
            status="offline_playable" if judgment.get("pass") is True else "action_not_confirmed"
        result.update(status=status,action=a,prefix=prefix)
    except Exception as exc:result.update(status="probe_error",error=str(exc)[:500])
    finally:
        save(manifest,cache)
        result.update(id=slug,assets=len(cache),missing=sorted(miss),fetch_errors=errors,external_blocked=sorted(blocked),decisions=decisions)
        save(final,result)

async def main():
    global LOCAL
    cache_server=ThreadingHTTPServer(("127.0.0.1",0),CacheHandler)
    LOCAL="http://127.0.0.1:"+str(cache_server.server_port)
    threading.Thread(target=cache_server.serve_forever,daemon=True).start()
    ap=argparse.ArgumentParser();ap.add_argument("--workers",type=int,default=8);ap.add_argument("--ids",nargs="*");args=ap.parse_args()
    rows=[json.loads(l) for l in SOURCE.read_text(encoding="utf8").splitlines()]
    queue=asyncio.Queue()
    for row in rows:
        if not args.ids or row["id"] in args.ids:queue.put_nowait(row)
    sem=asyncio.Semaphore(32)
    async with async_playwright() as pw:
        async def worker(index):
            await asyncio.sleep(index*1.5)
            while not queue.empty():
                row=queue.get_nowait()
                if (OUT/row["id"]/"result.json").exists():continue
                # Each game owns its browser. A single renderer failure cannot close another game.
                browser=await pw.chromium.launch(channel="chrome",args=["--enable-unsafe-swiftshader","--disable-background-networking","--autoplay-policy=no-user-gesture-required"])
                try:await screen(browser,row,sem)
                finally:await browser.close()
                print(row["id"],flush=True)
        await asyncio.gather(*(worker(i) for i in range(args.workers)))
if __name__=="__main__":asyncio.run(main())
