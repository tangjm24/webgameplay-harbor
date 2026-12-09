"""A second adapter: generate new Sokoban layouts, solve, and test mirrored controls."""
import argparse
import asyncio
from collections import deque
import hashlib
import json
import random
import shutil
import subprocess
import sys

from playwright.async_api import async_playwright
from factory import HERE, REPO
from offline import offline_page

BASE = REPO / "extensions/sokoban/environment/game"
DIRECTIONS = {"ArrowUp": (0,-1), "ArrowDown": (0,1), "ArrowLeft": (-1,0), "ArrowRight": (1,0)}


def solve(board):
    def position(tile):
        return next((x,y) for y,row in enumerate(board) for x,item in enumerate(row) if item == tile)
    player, box, goal = map(position, (4,2,3))
    queue = deque([(player, box, [])])
    seen = {(player,box)}
    while queue:
        player, box, path = queue.popleft()
        if box == goal:
            return path
        for key,(dx,dy) in DIRECTIONS.items():
            p = (player[0]+dx,player[1]+dy)
            b = (box[0]+dx,box[1]+dy) if p == box else box
            if board[p[1]][p[0]] == 1 or board[b[1]][b[0]] == 1 or (p,b) in seen:
                continue
            seen.add((p,b))
            queue.append((p,b,path+[key]))
    return None


def levels(seed):
    rng = random.Random(seed)
    cells = [(x,y) for y in range(1,6) for x in range(1,6)]
    for _ in range(2000):
        board = [[int(x in (0,6) or y in (0,6)) for x in range(7)] for y in range(7)]
        spots = rng.sample(cells,8)
        for tile,(x,y) in zip([4,2,3,1,1,1,1,1],spots):
            board[y][x] = tile
        path = solve(board)
        if path and 6 <= len(path) <= 25 and any(k in path for k in ("ArrowLeft","ArrowRight")):
            return board
    raise ValueError("No suitable layout within search budget")


def level_script(board):
    # The upstream progression signal requires a successor. Keep the original second level.
    src = (BASE/"scripts/data/levels.js").read_text(encoding="utf8")
    start = src.index("1: [")
    end = src.index("2: [",start)
    return (src[:start]+"1: "+json.dumps(board)+",\n        "+src[end:]).encode()


async def play(browser, files, keys):
    async with offline_page(browser,files,"window.Main?.level?.winCondition === 1") as page:
        for key in keys:
            await page.keyboard.press(key)
            if await page.evaluate("Main.levelId") > 1:
                break
        return await page.evaluate("Main.levelId")


def build(row, base_task):
    dest = REPO/"build/warehouse"/row["id"]
    shutil.copytree(base_task,dest,dirs_exist_ok=True)
    env = dest/"environment"
    relative = "scripts/data/levels.js"
    script = level_script(row["board"])
    (env/"game"/relative).write_bytes(script)
    manifest = env/"referee/assets.sha256"
    lines = [line if line.split("  ",1)[1] != relative else hashlib.sha256(script).hexdigest()+"  "+relative
             for line in manifest.read_text().splitlines()]
    manifest.write_text("\n".join(lines)+"\n",encoding="utf8",newline="\n")


async def main(args):
    subprocess.run([sys.executable,str(REPO/"extensions/sokoban/prepare.py")],check=True)
    originals = {p.relative_to(BASE).as_posix():p.read_bytes() for p in BASE.rglob("*") if p.is_file()}
    rows = []
    seen = set()
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=args.chrome)
        for seed in range(args.pairs):
            left = levels(seed)
            boards = [left,[row[::-1] for row in left]]
            paths = [solve(board) for board in boards]
            for i,board in enumerate(boards):
                key = json.dumps(board)
                if key in seen:
                    continue
                seen.add(key)
                files = {**originals,"scripts/data/levels.js":level_script(board)}
                empty, solved, swapped = await asyncio.gather(
                    play(browser,files,[]), play(browser,files,paths[i]), play(browser,files,paths[1-i]))
                row = dict(id=f"sokoban-{seed}-{'ab'[i]}",family=f"mirror-{seed}",seed=seed,board=board,
                           witness=paths[i],shortest_keys=len(paths[i]),empty_level=empty,
                           positive_level=solved,cross_level=swapped,qualified=(empty,solved,swapped)==(1,2,1))
                rows.append(row)
                if row["qualified"]:
                    build(row,REPO/"build/sokoban")
        await browser.close()
    (HERE/"warehouse-results.json").write_text(json.dumps(rows,indent=2)+"\n",encoding="utf8")
    print("Layouts:",len(rows),"qualified:",sum(r["qualified"] for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome")
    parser.add_argument("--pairs",type=int,default=12)
    asyncio.run(main(parser.parse_args()))
