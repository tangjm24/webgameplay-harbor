"""Step the browser clock during GUI inputs, including Unity animation and physics ticks."""
import asyncio
import time

async def install_clock(page):
    await page.clock.install(time="2026-01-01T00:00:00Z")
    await page.clock.pause_at("2026-01-01T00:00:01Z")

async def await_round(page,native):
    deadline=time.monotonic()+90
    while time.monotonic()<deadline:
        await page.clock.run_for(100)
        state=await page.evaluate(native)
        if state and state.get("raw")==1:
            await page.clock.run_for(1500)
            return
        await asyncio.sleep(.02)
    raise TimeoutError("No initialized Unity round under the controlled clock")

def make_clock(page,animated=False):
    async def advance(seconds):
        await page.clock.run_for(max(1,round(seconds*1000)))
    return advance

