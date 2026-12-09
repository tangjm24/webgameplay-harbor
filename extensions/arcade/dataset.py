"""Publish a compact index and verify generated task packs for both rule families."""
import hashlib
import json
from pathlib import Path

from factory import HERE, REPO


def load(name):
    return json.loads((HERE/name).read_text(encoding="utf8"))


def split(group):
    bucket = int(hashlib.sha256(group.encode()).hexdigest()[:8], 16) % 10
    return "test" if bucket == 0 else "dev" if bucket == 1 else "train"


def entry(adapter, game, instance, group, checks, task):
    for required in ("instruction.md", "environment/Dockerfile", "environment/referee/native.js",
                     "tests/test.sh", "tests/grade.py", "task.toml"):
        if not (task/required).is_file():
            raise ValueError(f"Missing {required} in {task}")
    manifest = task/"environment/referee/assets.sha256"
    for line in manifest.read_text().splitlines():
        digest, path = line.split("  ",1)
        if hashlib.sha256((task/"environment/game"/path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Asset mismatch: {task.name}/{path}")
    return dict(adapter=adapter, game=game, instance=instance, group=group, split=split(group),
                task_path=task.relative_to(REPO).as_posix(), instruction=(task/"instruction.md").read_text(),
                assets_sha256=hashlib.sha256(manifest.read_bytes()).hexdigest(), checks=checks)


def main():
    rows = []
    transfers = {(r["game"],r["seed"]):r["reward"] for r in load("transfer-results.json")}
    for r in load("results.json"):
        if not r["qualified"]:
            continue
        game = r["game"]
        key = f"{game}-{r['seed']}"
        checks = dict(empty=0, idle=0, replay=1, other_seed_replay=transfers.get((game,r["seed"])),
                      witness_calls=len(r["witness"]), native_target=r["threshold"])
        rows.append(entry("crisp-score",game,key,game,checks,REPO/"build/arcade"/key))
    for r in load("warehouse-results.json"):
        if r["qualified"]:
            checks = dict(empty=0,replay=1,mirror_replay=0,shortest_keys=r["shortest_keys"])
            rows.append(entry("sokoban-layout","sokoban",r["id"],r["family"],checks,REPO/"build/warehouse"/r["id"]))
    (HERE/"dataset.jsonl").write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows),encoding="utf8")
    print(f"{len(rows)} task packs verified; {len({r['game'] for r in rows})} distinct game IDs")


if __name__ == "__main__":
    main()
