"""Replay the other seed's witness without looking at frames; do not fit a new policy."""
import argparse
import asyncio
from collections import defaultdict
import json

from playwright.async_api import async_playwright
from factory import HERE, engine, game_files
from grade import reward
from qualify import episode


async def main(args):
    families = defaultdict(list)
    for row in json.loads((HERE/"results.json").read_text()):
        if row["qualified"]:
            families[row["game"]].append(row)
    bundle = engine()
    gate = asyncio.Semaphore(args.workers)
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=args.chrome)
        async def replay(target, source):
            async with gate:
                files = game_files(target["game"],target["seed"],bundle)
                async with episode(browser, files) as (page, act):
                    for tool, kwargs in source["witness"]:
                        await act(tool, kwargs)
                    state = await page.evaluate("harborRead()")
                return dict(game=target["game"],seed=target["seed"],source_seed=source["seed"],
                            peak=state["peak"],threshold=target["threshold"],reward=reward(state,target))
        jobs = [replay(target, source) for group in families.values() for target,source in
                zip(group, group[1:]+group[:1]) if len(group)>1]
        results = await asyncio.gather(*jobs)
        await browser.close()
    (HERE/"transfer-results.json").write_text(json.dumps(results,indent=2)+"\n",encoding="utf8")
    print("Transfers:",len(results),"passed:",sum(r["reward"] for r in results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome")
    parser.add_argument("--workers",type=int,default=4)
    asyncio.run(main(parser.parse_args()))
