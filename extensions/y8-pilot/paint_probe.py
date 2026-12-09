"""Check whether the downloaded Unity build supports guest gameplay with all external requests blocked."""
import asyncio
import base64
import json
from urllib.parse import urlsplit
from fastmcp import Client
from playwright.async_api import async_playwright
from probe import here,root,action_driver,create_server
async def main():
    path=root/"build/y8-paint-test"
    dest=here/"evidence/paint_swipe_3d/offline"
    dest.mkdir(parents=True,exist_ok=True)
    async with async_playwright() as p:
        b=await p.chromium.launch(executable_path="C:/Program Files/Google/Chrome/Application/chrome.exe",args=["--enable-unsafe-swiftshader","--use-angle=swiftshader"])
        ctx=await b.new_context(viewport={"width":1100,"height":850},service_workers="block")
        log={"blocked":[],"errors":[],"actions":[]}
        async def asset(route):
            u=urlsplit(route.request.url)
            f=path/u.path.lstrip("/")
            if u.netloc!="127.0.0.1" or not f.is_file():
                log["blocked"].append(route.request.url.split('?')[0])
                return await route.abort()
            await route.fulfill(path=f)
        await ctx.route("**/*",asset)
        pg=await ctx.new_page()
        pg.on("pageerror",lambda e:log["errors"].append(str(e)))
        await pg.goto("http://127.0.0.1/index.html")
        act=action_driver(pg)
        async def dispatch(t,a):
            await act(t,a)
            return await pg.screenshot(type="jpeg")
        async with Client(create_server(dispatch)) as c:
            plan=[("wait",dict(ms=5000))]*3+[("click",dict(x=550,y=y)) for y in [595,665,595,665]]+[("wait",{"ms":1700})]+[("drag",dict(x=550,y=425,end_x=x,end_y=y)) for x,y in [(700,425),(550,650),(350,425),(550,230)]]+[("wait",{"ms":2000})]
            for i,(t,a) in enumerate(plan):
                r=await c.call_tool(t,a);log["actions"].append([t,a]);(dest/f"{i:02}.jpg").write_bytes(base64.b64decode(r.content[0].data))
        log["storage"]=await pg.evaluate("async()=>({keys:Object.keys(localStorage),db:await indexedDB.databases()})")
        log["files"]=await pg.evaluate("""async()=>{const db=await new Promise(r=>{let q=indexedDB.open('/idbfs');q.onsuccess=()=>r(q.result)});if(!db.objectStoreNames.contains('FILE_DATA'))return [];let s=db.transaction('FILE_DATA').objectStore('FILE_DATA');return await new Promise(resolve=>{let q=s.openCursor(),files=[];q.onsuccess=()=>{let c=q.result;if(!c)return resolve(files);files.push([c.key,c.value.contents?.length,c.value.contents?.length<50000?new TextDecoder().decode(c.value.contents):null]);c.continue()}})}""")
        prefs=[(k,n,t or "") for k,n,t in log["files"] if k.endswith("/PlayerPrefs")]
        log["files"]=[dict(name="PlayerPrefs",bytes=n,game_progress_key_seen=any(word in t.lower() for word in ["level","stage","paint"])) for k,n,t in prefs]
        (dest/"log.json").write_text(json.dumps(log,indent=2))
        await b.close()
if __name__=="__main__":asyncio.run(main())
