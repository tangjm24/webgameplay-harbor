"""Discover score objectives and validate their witnesses in fresh offline browsers."""
import argparse
import asyncio
import hashlib
import json
import random
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from offline import offline_page

from playwright.async_api import async_playwright
from factory import CATALOG, HERE, REPO, engine, game_files
from game_clock import make_clock
from grade import reward

sys.path.insert(0, str(REPO / "environment/referee"))
from gui import action_driver

START = ("click", {"x": 550, "y": 425, "hold_ms": 80})


@asynccontextmanager
async def episode(browser, assets):
    async with offline_page(browser, assets, "window.harborRead?.() != null") as page:
        yield page, action_driver(page, make_clock(page, animated=False))


def probes():
    positions = [(550,425),(420,330),(670,480),(475,500),(625,350),(550,425)]
    for mode in ("tap", "hold", "sweep"):
        actions = [START]
        for i in range(18):
            x, y = positions[i % len(positions)]
            if mode == "sweep" and i % 3:
                actions.append(("move", dict(x=x, y=y)))
            else:
                actions.append(("click", dict(x=x, y=y, hold_ms=480 if mode=="hold" else 80)))
        yield mode, actions
    for pattern in (11, 23, 37):
        rng = random.Random(pattern)
        actions = [START]
        for i in range(28):
            x = rng.randrange(230, 871)
            y = rng.randrange(105, 746)
            if pattern == 37 and i % 2:
                actions.append(("move", dict(x=x, y=y)))
            else:
                actions.append(("click", dict(x=x, y=y, hold_ms=rng.choice([50,150,320]))))
        yield f"scatter-{pattern}", actions


async def qualify(browser, name, seed, bundle):
    row = {"game": name, "seed": seed, "qualified": False}
    assets = game_files(name, seed, bundle)
    try:
        async with episode(browser, assets) as (page, act):
            empty = await page.evaluate("harborRead()")
            await act(*START)
            await page.evaluate("() => {for(let i=0;i<1500;i++) harborTick()}")
            idle = await page.evaluate("harborRead()")
        row.update(empty=empty, idle=idle)
        floor = max(empty["peak"], idle["peak"], 0)
        for mode, actions in probes():
            witness = []
            async with episode(browser, assets) as (page, act):
                for tool, args in actions:
                    await act(tool, args)
                    witness.append([tool, args])
                    state = await page.evaluate("harborRead()")
                    if state["played"] and state["peak"] > floor:
                        break
            if state["peak"] <= floor:
                continue
            goal = dict(game=name, seed=seed, threshold=state["peak"])
            async with episode(browser, assets) as (page, act):
                for tool, args in witness:
                    await act(tool, args)
                replay = await page.evaluate("harborRead()")
                frame = await page.screenshot()
            if reward(empty, goal) or reward(idle, goal) or reward(replay, goal) != 1:
                raise ValueError("Cold replay or negative control disagreed with goal")
            row.update(qualified=True, threshold=goal["threshold"], probe=mode,
                       witness=witness, replay=replay, frame_sha256=hashlib.sha256(frame).hexdigest())
            return row
        row["reason"] = "no_witness_above_idle"
    except Exception as error:
        row.update(reason="runtime_or_replay_error", detail=str(error)[:400])
    return row


async def main(args):
    bundle = engine()
    names = args.games or sorted(CATALOG)
    semaphore = asyncio.Semaphore(args.workers)
    results = []
    pairs = [(name, seed) for seed in args.seeds for name in names]
    if args.retry_rejected:
        old = json.loads(args.output.read_text(encoding="utf8"))
        results = [r for r in old if r["qualified"] or r.get("reason") != "no_witness_above_idle"]
        pairs = [(r["game"], r["seed"]) for r in old if r.get("reason") == "no_witness_above_idle"]
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=args.chrome, args=[
            "--disable-background-timer-throttling","--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows"])
        async def run(name, seed):
            async with semaphore:
                return await qualify(browser, name, seed, bundle)
        tasks = [asyncio.create_task(run(name, seed)) for name, seed in pairs]
        for future in asyncio.as_completed(tasks):
            row = await future
            results.append(row)
            print(len(results), row["game"], row.get("reason","accepted"), flush=True)
        await browser.close()
    data = sorted(results, key=lambda r: (r["game"],r["seed"]))
    tmp = args.output.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n",encoding="utf8")
    tmp.replace(args.output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", help="Path to a local Chromium binary")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seeds", type=int, nargs="+", default=[17])
    parser.add_argument("--games", nargs="+", choices=sorted(CATALOG))
    parser.add_argument("--retry-rejected",action="store_true",help="Reprobe only instances without a witness")
    parser.add_argument("--output",type=Path,default=HERE/"results.json")
    asyncio.run(main(parser.parse_args()))
