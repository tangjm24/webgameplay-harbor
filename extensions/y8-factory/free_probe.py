"""Give a coding agent one sealed game and one objective inside a disposable Daytona VM."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
from itertools import count
import json
import os
from pathlib import Path
import shlex
import tarfile
import time
from uuid import uuid4

from daytona import CreateSandboxFromImageParams, Daytona, Image
from judge_transport import complete
from unity_flash import CAP, ROOT, read

WORK="/tmp/game-work"
LAUNCH="""from pathlib import Path
from playwright.async_api import async_playwright
from unity_cache import serve
from contextlib import asynccontextmanager

@asynccontextmanager
async def browser():
    root=Path(__file__).resolve().parent
    async with async_playwright() as p:
        b=await p.chromium.launch(args=["--enable-unsafe-swiftshader","--disable-dev-shm-usage","--no-sandbox"])
        try:
            ctx=await b.new_context(viewport={"width":1100,"height":850},service_workers="block")
            await serve(ctx,root/"assets",root/"cache.json")
            yield ctx
        finally:await b.close()

URL="http://127.0.0.1/index.html?key=y8&value=default"
"""

def archive(slug, dest):
    manifest=read(CAP/slug/"manifest.json")
    cache=dict(entry=next(iter(manifest)),bindings={u:dict(file=v["sha256"],mime=v["type"]) for u,v in manifest.items()})
    with tarfile.open(dest,"w:gz",compresslevel=1) as tar:
        for name,data in {"offline.py":LAUNCH,"cache.json":json.dumps(cache),"unity_cache.py":Path(__file__).with_name("unity_cache.py").read_text("utf8")}.items():
            raw=data.encode()
            item=tarfile.TarInfo(name)
            item.size=len(raw)
            tar.addfile(item,io.BytesIO(raw))
        for digest,path in {v["sha256"]:CAP/"assets"/v["path"] for v in manifest.values()}.items():
            if hashlib.sha256(path.read_bytes()).hexdigest()!=digest:raise ValueError("Game asset checksum mismatch")
            tar.add(path,arcname="assets/"+digest,recursive=False)

def transfer_command(box,command):
    for attempt in range(3):
        try:
            result=box.process.exec(command)
            if result.exit_code:raise IOError(result.result[-200:])
            return result.result.strip()
        except Exception:
            if attempt==2:raise
            time.sleep(2**attempt)

def upload_game(box,path):
    target="/tmp/offline-game.tar.gz"
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    check=f"echo '{digest}  {target}' | sha256sum -c -"
    try:
        box.fs.upload_file(str(path),target)
    except Exception:
        folder="/tmp/transfer-"+uuid4().hex
        transfer_command(box,"mkdir "+folder)
        def put(i):
            with path.open("rb") as stream:
                stream.seek(i*49152)
                data=base64.b64encode(stream.read(49152)).decode("ascii")
            transfer_command(box,f"printf %s {data} | base64 -d > {folder}/{i:08d}")
        with ThreadPoolExecutor(4) as workers:
            list(workers.map(put,range((path.stat().st_size+49151)//49152)))
        transfer_command(box,f"cat {folder}/* > {target}")
    transfer_command(box,check)

def download_reader(box,dest):
    target="/tmp/reader-results.tar.gz"
    digest=transfer_command(box,f"sha256sum {target}").split()[0]
    try:
        data=box.fs.download_file(target)
        if hashlib.sha256(data).hexdigest()!=digest:raise IOError("Short archive")
    except Exception:
        size=int(transfer_command(box,f"stat -c %s {target}"))
        def get(i):
            encoded=transfer_command(box,f"dd if={target} bs=24576 skip={i} count=1 status=none | base64 -w0")
            return base64.b64decode(encoded,validate=True)
        with ThreadPoolExecutor(4) as workers:
            data=b"".join(workers.map(get,range((size+24575)//24576)))
        if hashlib.sha256(data).hexdigest()!=digest:raise IOError("Archive checksum mismatch")
    dest.write_bytes(data)

def run(args):
    out=getattr(args,"output_dir",None) or ROOT/"build/free-probe"/args.game/uuid4().hex[:12]
    out.mkdir(parents=True)
    client=Daytona()
    if args.box:
        box=client.get(args.box)
    else:
        image=Image.base("mcr.microsoft.com/playwright/python:v1.55.0-noble").run_commands(
            "pip install playwright==1.55.0 brotli","apt-get update && apt-get install -y --no-install-recommends wabt ripgrep")
        params=CreateSandboxFromImageParams(image=image,network_block_all=True,ephemeral=True,auto_stop_interval=20)
        while True:
            try:
                box=client.create(params,timeout=550)
                break
            except Exception as exc:
                if "total cpu limit exceeded" not in str(exc).lower():raise
                time.sleep(45)
    try:
        (out/"sandbox.json").write_text(json.dumps({"id":box.id}),"utf8")
        stage=out/"game.tar.gz"
        archive(args.game,stage)
        upload_game(box,stage)
        init=box.process.exec(f"mkdir -p {WORK}/output && tar xzf /tmp/offline-game.tar.gz -C {WORK}")
        if init.exit_code:raise RuntimeError(init.result)
        system=f"""You are a coding agent in a disposable Linux sandbox. The working directory contains the complete offline game. offline.py supplies an async browser() context manager yielding a Playwright BrowserContext; open URL from the same module. Use the terminal as you choose. Deliver runnable files and reproduction instructions in output/. Implement and test a reader for the user's goal based on the game's own state. Preserve game rules and state during observation. Report exactly what you ran and what remains unverified. Reply with a final answer when finished."""
        messages=[dict(role="system",content=system),dict(role="user",content=args.goal)]
        (out/"input.json").write_text(json.dumps(messages,ensure_ascii=False,indent=2),"utf8")
        terminal=dict(type="function",function=dict(name="terminal",description="Run a shell command in the offline game sandbox.",parameters=dict(type="object",properties=dict(command=dict(type="string")),required=["command"])))
        audit=[]
        for step in count(1):
            response=complete(dict(model=os.environ["Y8_JUDGE_MODEL"],messages=messages,tools=[terminal]),source=True)
            choice=response["choices"][0]
            msg=choice["message"]
            calls=msg.get("tool_calls") or []
            with (out/"requests.jsonl").open("a",encoding="utf8") as log:
                log.write(json.dumps(dict(step=step,request_id=response["id"],finish_reason=choice.get("finish_reason"),usage=response.get("usage"),tool_calls=len(calls)))+"\n")
            if not calls and not (msg.get("content") or "").strip():
                raise ValueError(f"Model returned neither a tool call nor a final answer: {choice.get('finish_reason')}")
            messages.append({k:msg[k] for k in ("role","content","reasoning_content","tool_calls") if k in msg})
            if not calls:
                (out/"agent-report.txt").write_text(msg.get("content") or "","utf8")
                break
            for call in calls:
                try:
                    cmd=json.loads(call["function"]["arguments"])["command"]
                    result=box.process.exec("bash -c "+shlex.quote(cmd),cwd=WORK)
                    reply=f"exit={result.exit_code}\n{result.result}"
                except Exception as exc:
                    reply=f"Tool error: {type(exc).__name__}: {str(exc)[:500]}"
                audit.append(dict(step=step,request_id=response["id"],tool=call["function"],output=reply))
                (out/"tools.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2),"utf8")
                messages.append(dict(role="tool",tool_call_id=call["id"],content=reply))
        print(f"{out} agent_finished, {len(audit)} tool calls",flush=True)
    finally:
        try:
            pack=box.process.exec(f"tar czf /tmp/reader-results.tar.gz -C {WORK} output")
            if pack.exit_code==0:download_reader(box,out/"reader-results.tar.gz")
        finally:client.delete(box)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game")
    parser.add_argument("goal")
    parser.add_argument("--box",help="Precreated disposable, egress-blocked sandbox; deleted on exit")
    run(parser.parse_args())
