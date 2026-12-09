"""Replay cache-only Unity builds with a private WASM observer. All gameplay uses GUI MCP."""
import argparse
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import time
from urllib.parse import urlsplit
from browser_probe import Client,create_server,async_playwright,action_driver
from grade import reward
from offline_screen import visual,action
from unity_flash import ROOT,CAP,OUT,read,save

def assemble(slug):
    folder=OUT/slug
    run_name=os.environ.get("Y8_EVENT_RUN")
    if run_name:
        if not re.fullmatch(r"[a-z0-9_-]+",run_name):raise ValueError("Invalid trial name")
        source=folder;folder=source/"runs"/run_name;folder.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source/"event-plan.json",folder/"event-plan.json")
        if not (folder/"game.wasm").exists():os.link(source/"game.wasm",folder/"game.wasm")
    event_mode=(folder/"event-plan.json").exists() and not (folder/"plan.json").exists()
    plan=read(folder/("event-plan.json" if event_mode else "plan.json"))
    task=folder/"task";env=task/"environment";ref=env/"referee";assets=env/"game"
    assets.mkdir(parents=True,exist_ok=True);ref.mkdir(exist_ok=True)
    manifest=read(CAP/slug/"manifest.json");entry=next(iter(manifest))
    bindings={}
    for u,m in manifest.items():
        src=CAP/"assets"/m["path"];dst=assets/m["sha256"]
        if not dst.exists():os.link(src,dst)
        if hashlib.sha256(dst.read_bytes()).hexdigest()!=m["sha256"]:raise ValueError("Cache integrity mismatch")
        bindings[u]=dict(file=dst.name,mime=m["type"])
    packed=plan["wasm_sha256"]
    origin=OUT/slug/"wasm-origin.json"
    if origin.exists() and read(origin)["decoded"]==packed:packed=read(origin)["packed"]
    if packed not in [v["file"] for v in bindings.values()]:raise ValueError("Wrong WASM build")
    cache=dict(entry=entry,bindings=bindings)
    if event_mode:
        from unity_observe import CAPTURE, instrument
        observed,seed=instrument(folder/"game.wasm",plan,os.environ.get("Y8_FIXED_ENGINE_SEED")=="1")
        if seed:save(folder/"seed.json",seed)
        digest=hashlib.sha256(observed).hexdigest()
        (assets/digest).write_bytes(observed)
        for row in bindings.values():
            if row["file"]==packed:row["file"]=digest
        cache["capture"]=CAPTURE
    manual=os.environ.get("Y8_STEP_CLOCK")=="frames"
    if manual:
        from unity_frames import attach
        js,=[r for u,r in bindings.items() if ".framework.js" in u]
        framework=attach((assets/js["file"]).read_bytes())
        digest=hashlib.sha256(framework).hexdigest()
        (assets/digest).write_bytes(framework);js["file"]=digest
    save(ref/"cache.json",cache)
    for name in ["gui.py","start.sh"]:shutil.copyfile(ROOT/"environment/referee"/name,ref/name)
    for name in ["Dockerfile","gui_client.py"]:shutil.copyfile(ROOT/"environment"/name,env/name)
    controlled=os.environ.get("Y8_STEP_CLOCK") in ("1","frames")
    if event_mode:
        forwarder=env/"gui_client.py"
        forwarder.write_text(forwarder.read_text(encoding="utf8").replace("sock.settimeout(20)","sock.settimeout(110)"),encoding="utf8")
        gui=ref/"gui.py"
        gui_source=gui.read_text(encoding="utf8").replace("count >= 40","count >= 1200").replace("40 GUI calls","1200 GUI calls")
        if os.environ.get("Y8_STRICT_BOUNDARY")=="1":
            evidence='state=await page.evaluate(Path(__file__).with_name("native.js").read_text())\n                with Path("/logs/verifier/gui-native.jsonl").open("a") as fp:fp.write(json.dumps({"tool": request["tool"], "state":state})+"\\n")'
            gui_source=gui_source.replace('count += 1',evidence+'\n                count += 1')
        gui.write_text(gui_source,encoding="utf8")
    script=(ROOT/"environment/referee/session.py").read_text()
    a=script.index("async def local_asset");b=script.index("async def main",a)
    script=script[:a]+"from unity_cache import serve\n\n"+script[b:]
    script=script.replace('await context.route(re.compile(r"^https?://"), local_asset)','await serve(context, ROOT, Path(__file__).with_name("cache.json"))')
    # Offline SDK or asset request exceptions are retained in the log. Native reader must independently initialize.
    script=script.replace('raise RuntimeError("; ".join(failures))','(LOG/"page-errors.json").write_text(json.dumps(failures))')
    if controlled:
        shutil.copyfile(Path(__file__).with_name("unity_frames.py" if manual else "unity_clock.py"),ref/"game_clock.py")
        script=script.replace("await page.goto(", "from game_clock import install_clock,await_round\n        await install_clock(page)\n        await page.goto(")
        script=script.replace('await page.wait_for_function(NATIVE, timeout=60000)','await await_round(page,NATIVE)')
    else:
        (ref/"game_clock.py").unlink(missing_ok=True)
    (ref/"session.py").write_text(script,encoding="utf8")
    shutil.copyfile(Path(__file__).with_name("unity_cache.py"),ref/"unity_cache.py")
    native="""() => {
      const plan=PLAN;
      const instance=Object.values(Object.getOwnPropertyDescriptors(window)).map(d=>d.value).find(v=>{try{return v && typeof v==="object" && Object.getOwnPropertyDescriptor(v,"Module")?.value?.canvas instanceof HTMLCanvasElement}catch{return false}});
      if(!instance)return null;
      const heap=instance.Module.HEAPU8 ?? instance.Module.HEAP32;
      if(!heap?.buffer)return null;
      const mem=new DataView(heap.buffer);
      let addr=plan.root;
      for(const offset of plan.offsets.slice(0,-1)){
        if(addr<4 || (addr&3) || addr+offset+4>mem.byteLength)return {engine:"unity",scene:"menu",score:0};
        addr=mem.getUint32(addr+offset,true);
      }
      if(addr<4||(addr&3)||addr+plan.offsets.at(-1)+4>mem.byteLength)return {engine:"unity",scene:"menu",score:0};
      if(mem.getUint32(addr,true)!==mem.getUint32(plan.root,true))return {engine:"unity",scene:"menu",score:0};
      let field=addr+plan.offsets.at(-1);
      let raw=plan.width===4?mem.getInt32(field,true):mem.getUint8(field);
      return {engine:"unity",scene:"round",score:Number(raw===plan.equals),raw};
    }""".replace("PLAN",json.dumps({k:plan.get(k) for k in ("root","offsets","width","equals")}))
    if event_mode:
        from unity_observe import READER
        native=READER
    (ref/"native.js").write_text(native)
    (ref/"assets.sha256").write_text("".join(f"{f.name}  {f.name}\n" for f in sorted(assets.iterdir())),newline="\n")
    shutil.copyfile(ROOT/"task.toml",task/"task.toml")
    if event_mode:
        config=task/"task.toml"
        config.write_text(config.read_text().replace("timeout_sec = 600","timeout_sec = 1800"),encoding="utf8")
    instruction="Use the GUI to finish the current level. Leave the completed level on screen."
    if plan.get("objective")=="stage_unlock":instruction="Use the GUI to unlock the next stage. Stop once it is unlocked."
    if plan.get("objective")=="first_gameplay_credit":instruction=plan["instruction"]
    (task/"instruction.md").write_text(instruction,encoding="utf8")
    tests=task/"tests";tests.mkdir(exist_ok=True)
    shutil.copyfile(ROOT/"tests/test.sh",tests/"test.sh")
    shutil.copyfile(Path(__file__).with_name("grade.py"),tests/"grade.py")
    save(tests/"goal.json",dict(engine="unity",scene="round",threshold=1))
    return folder,assets,ref,native

async def test(slug):
    from unity_cache import serve
    folder,assets,ref,native=assemble(slug);old=read(CAP/slug/"result.json")
    retry_hold=int(os.environ.get("Y8_REPLAY_HOLD_MS","0"))
    retry_trace=read(folder/"runtime.json")["known"]["actions"] if retry_hold else None
    if os.environ.get("Y8_SAVED_SEARCH"):
        retry_trace=read(Path(os.environ["Y8_SAVED_SEARCH"]))["search"]["actions"]
    observation=OUT/slug/"terminal-review/observations.json"
    if not retry_trace and observation.is_file():
        history=read(observation)
        decisions=history.get("decisions") or []
        if decisions and decisions[-1]["review"].get("state")=="win" and all(d["frame"].startswith("frame-") for d in decisions):
            retry_trace=[step for step in history["actions"] if step[0]!="screenshot"]
    if retry_trace and retry_hold:
        retry_trace=[[t,dict(a,hold_ms=retry_hold) if t=="click" else a] for t,a in retry_trace]

    if os.environ.get("Y8_REUSE_GUI_MOVES")=="1":
        prior_folder=Path(os.environ.get("Y8_WITNESS_SOURCE",OUT/slug))
        prior=read(prior_folder/"replay.json")["search"]["actions"]
        retry_trace=[["wait",{"ms":4500}]]+old["prefix"]
        prefix_len=1+len(old["prefix"])
        for t,a in prior[prefix_len:]:
            if t not in ("wait","screenshot"):
                retry_trace.extend([[t,a],["wait",{"ms":1800}]])
    descriptions=(ROOT/"build/y8-factory-run/ledger.jsonl").read_text(encoding="utf8").splitlines()
    metadata=next(json.loads(line)["metadata"] for line in descriptions if json.loads(line)["id"]==slug)
    controls=metadata["controls"]
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(channel="chrome",args=["--enable-unsafe-swiftshader","--autoplay-policy=no-user-gesture-required"])
        async def run(label,trace,search=False):
            ctx=await browser.new_context(viewport={"width":1100,"height":850},service_workers="block")
            try:
                await serve(ctx,assets,ref/"cache.json")
                page=await ctx.new_page()
                controlled=os.environ.get("Y8_STEP_CLOCK") in ("1","frames")
                if controlled:
                    if os.environ.get("Y8_STEP_CLOCK")=="frames":
                        from unity_frames import install_clock,await_round,make_clock
                    else:
                        from unity_clock import install_clock,await_round,make_clock
                    await install_clock(page)
                await page.goto("http://127.0.0.1/index.html?key=y8&value=default",wait_until="commit")
                if controlled:await await_round(page,native)
                else:await page.wait_for_function(native,timeout=75000)
                driver=action_driver(page,make_clock(page) if controlled else None);states=[await page.evaluate(native)];actions=[]
                async def dispatch(t,a):
                    await driver(t,a);return await page.screenshot(type="jpeg",quality=72)
                async with Client(create_server(dispatch)) as client:
                    async def step(t,a):
                        res=await client.call_tool(t,a)
                        frame=folder/(label+"-last.jpg");frame.write_bytes(base64.b64decode(res.content[0].data))
                        state=await page.evaluate(native)
                        if state is None:raise ValueError("Native reader lost")
                        if t!="screenshot":actions.append([t,a]);states.append(state)
                        return frame
                    for t,a in trace:
                        await step(t,a)
                        if search and states[-1]["score"]:break
                    history=[]
                    if search:
                        for i in range(int(os.environ.get("Y8_GUI_STEPS","20"))):
                            if states[-1]["score"]:break
                            frame=await step("screenshot",{})
                            f=folder/f"play-{i}.jpg";shutil.copyfile(frame,f)
                            prompt="Decide the next GUI input for this task: "+(folder/"task/instruction.md").read_text("utf8")+". Follow tutorial hand carefully. Use the documented input type. Compare with the previous move and change strategy if the board is unchanged. Return one JSON object with state (menu/gameplay/loading), why, action (click/drag/key_press), normalized x,y,end_x,end_y or key. Do not advance after a win. Controls: "+str(controls)+". Goal from catalog: "+str(metadata.get("description",""))+". Recent actual moves: "+str([{k:v for k,v in h.items() if k in ("action","x","y","end_x","end_y","key")} for h in history[-5:]])
                            started=time.monotonic();d=await asyncio.to_thread(visual,prompt,[f]);delay=round((time.monotonic()-started)*1000)
                            while not controlled and delay>0:
                                part=min(5000,delay);actions.append(["wait",{"ms":part}]);states.append(await page.evaluate(native));delay-=part
                            history.append(d);save(folder/"gui-decisions.json",history)
                            move=action(d)
                            if states[-1]["score"]:break
                            if move:
                                if move[0]=="click":move[1]["hold_ms"]=int(os.environ.get("Y8_PLAY_CLICK_MS","100"))
                                await step(*move)
                            await step("wait",{"ms":1000})
                return dict(actions=actions,states=states)
            finally:await ctx.close()
        try:
            evidence={}
            evidence["empty"]=await run("empty",[["wait",{"ms":2200}]])
            save(folder/"replay.json",evidence)
            trace=retry_trace or ([["wait",{"ms":4500}]]+old["prefix"])
            evidence["search"]=await run("search",trace,not retry_trace or os.environ.get("Y8_REUSE_GUI_MOVES")=="1")
            if retry_trace and not evidence["search"]["states"][-1]["score"] and not os.environ.get("Y8_SAVED_SEARCH"):
                evidence["search"]=await run("search",[["wait",{"ms":4500}]]+old["prefix"],True)
            save(folder/"replay.json",evidence)
            if not evidence["search"]["states"][-1]["score"]:
                raise ValueError("No winning GUI witness in exploration")
            full=evidence["search"]["actions"]
            evidence["known"]=await run("known",full)
            save(folder/"replay.json",evidence)
            goal=read(folder/"task/tests/goal.json")
            scores={n:reward(evidence[n]["states"][-1],goal) for n in ("empty","known")}
            if scores!={"empty":0,"known":1}:raise ValueError(f"Native state controls differ {scores}")
            save(folder/"runtime.json",{n:evidence[n] for n in scores})
            save(folder/"qualified.json",dict(scores=scores,build=hashlib.sha256((ref/"native.js").read_bytes()+(ref/"assets.sha256").read_bytes()).hexdigest()))
        finally:await browser.close()
if __name__=="__main__":
    import sys
    for slug in sys.argv[1:]:
        try:asyncio.run(test(slug));status=dict(status="qualified")
        except Exception as e:status=dict(status="runtime_incomplete",reason=str(e)[:400])
        dest=OUT/slug
        if os.environ.get("Y8_EVENT_RUN"):dest=dest/"runs"/os.environ["Y8_EVENT_RUN"]
        save(dest/"runtime-result.json",status);print(slug,status,flush=True)

