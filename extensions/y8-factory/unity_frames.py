"""Advance the original Emscripten Unity main loop by whole fixed-duration frames."""
import asyncio
import time

INIT="""(() => {
  let runner, tick=0;
  Object.defineProperty(window,"__harborEngineClock",{value:{
    now:()=>1000+tick*20,
    schedule:f=>{runner=f},
    step:()=>{if(!runner)return false;const f=runner;runner=null;tick++;f();return true}
  }});
})()"""

def attach(framework):
    pairs=[
        (b"Browser.requestAnimationFrame(Browser.mainLoop.runner)",b"window.__harborEngineClock.schedule(Browser.mainLoop.runner)"),
        (b"_emscripten_get_now=(()=>performance.now())",b"_emscripten_get_now=(()=>window.__harborEngineClock.now())"),
        (b"__emscripten_date_now(){return Date.now()}",b"__emscripten_date_now(){return 1767225600000+window.__harborEngineClock.now()}"),
    ]
    for src,dst in pairs:
        if framework.count(src)!=1:raise ValueError("Unsupported Emscripten main-loop clock")
        framework=framework.replace(src,dst)
    framework=framework.replace(b"]=e.timeStamp",b"]=window.__harborEngineClock.now()")
    return framework

async def install_clock(page):
    await page.add_init_script(script=INIT)

async def await_round(page,native):
    deadline=time.monotonic()+90
    while time.monotonic()<deadline:
        await page.evaluate("window.__harborEngineClock.step()")
        state=await page.evaluate(native)
        if state and state.get("raw")==1:
            await make_clock(page)(1.5)
            return
        await asyncio.sleep(.015)
    raise TimeoutError("Unity never initialized the episode")

def make_clock(page,animated=False):
    async def advance(seconds):
        frames=max(1,round(seconds*50))
        # Yield to Chromium between simulation frames so input, rendering and video advance.
        await page.evaluate("""async n=>{
          await new Promise(requestAnimationFrame);
          for(let i=0;i<n;i++){
            if(!window.__harborEngineClock.step())throw Error("Missing Unity frame");
            await new Promise(resolve=>setTimeout(resolve,0));
          }
        }""",frames)
    return advance

