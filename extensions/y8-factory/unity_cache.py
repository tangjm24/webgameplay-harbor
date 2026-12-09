"""Serve only registered assets of a sealed build, including captured static SDKs."""
import json
from urllib.parse import urlsplit,urljoin
async def serve(ctx, root, config):
    cache=json.loads(config.read_text(encoding="utf8"))
    if "capture" in cache:await ctx.add_init_script(script=cache["capture"])
    entry=cache["entry"];u=urlsplit(entry);base=u.scheme+"://"+u.netloc+u.path.rstrip("/")+"/"
    async def route(r):
        loc=urlsplit(r.request.url);url=r.request.url
        if loc.netloc=="127.0.0.1":
            url=entry if loc.path=="/index.html" else urljoin(base,loc.path.lstrip("/"))+("?"+loc.query if loc.query else "")
        meta=cache["bindings"].get(url)
        if meta is None or r.request.method!="GET":return await r.abort()
        return await r.fulfill(path=root/meta["file"],content_type=meta["mime"])
    await ctx.route("**/*",route)
    await ctx.route_web_socket("**/*",lambda ws:ws.close())

