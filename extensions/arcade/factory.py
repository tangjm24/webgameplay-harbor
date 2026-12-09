"""Materialize standalone offline Harbor tasks from browser-qualified candidates."""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BUILD = REPO / "build/arcade"
CATALOG = json.loads((HERE / "catalog.json").read_text())


def engine():
    source = (HERE / "assets/bundle.js").read_text(encoding="utf8")
    # Preserve native input, update, drawing and score logic. Replace only its scheduler.
    start = source.index("        loopFrameRequestId = requestAnimationFrame(update$3);")
    end = source.index("        update$4();", start)
    source = source[:start] + source[end:]
    anchor = "    exports.onLoad = onLoad;"
    assert source.count(anchor) == 1
    return source.replace(anchor, """    let peak = 0, played = false;
    window.harborTick = () => {
        const live = state === 'inGame';
        update$3();
        if (live) {
            played = true;
            peak = Math.max(peak, exports.score);
        }
    };
    window.harborRead = () => {
        if (state === 'error') throw Error('Native game runtime error');
        if (!document.querySelector('canvas') || !state) return null;
        return {game: HARBOR_GAME, seed: HARBOR_SEED, phase: state, played, peak};
    };
""" + anchor)


def game_files(name, seed, bundle):
    body = (HERE / "assets/games" / f"{name}.js").read_bytes()
    if hashlib.sha256(body).hexdigest() != CATALOG[name]["sha256"]:
        raise ValueError(f"Unexpected game source: {name}")
    html = f"""<!doctype html><meta charset=utf-8>
<script>const HARBOR_GAME={json.dumps(name)}, HARBOR_SEED={int(seed)};
// Some titles and the engine seed their own PRNG from Math.random.
let entropy=HARBOR_SEED>>>0;
Math.random=()=>((entropy=(Math.imul(1664525,entropy)+1013904223)>>>0)/4294967296);
</script><script src="bundle.js"></script><script src="main.js"></script>
<body><script>
window.options=Object.assign({{}},window.options,{{isSoundEnabled:false,isPlayingBgm:false,
isCapturing:false,isReplayEnabled:false,isRewindEnabled:false,theme:"simple"}});
onLoad();
</script></body>"""
    return {"index.html": html.encode(), "main.js": body, "bundle.js": bundle.encode()}


def materialize(name, seed, threshold, bundle):
    task = BUILD / f"{name}-{seed}"
    env = task / "environment"
    ref = env / "referee"
    for p in (env / "game", ref, task / "tests"):
        p.mkdir(parents=True, exist_ok=True)
    for key, body in game_files(name, seed, bundle).items():
        (env / "game" / key).write_bytes(body)
    shutil.copy2(HERE / "assets" / (CATALOG[name]["repo"]+"-LICENSE.txt"), env/"game/LICENSE-game.txt")
    shutil.copy2(HERE / "assets/crisp-game-lib-LICENSE.txt", env/"game/LICENSE-engine.txt")
    manifest = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted((env/"game").iterdir()))
    (ref / "assets.sha256").write_text(manifest, encoding="utf8", newline="\n")
    for key in ("session.py", "gui.py", "start.sh"):
        shutil.copy2(REPO / "environment/referee" / key, ref)
    shutil.copy2(HERE / "game_clock.py", ref)
    (ref / "native.js").write_text("() => window.harborRead?.() || null", encoding="utf8")
    for key in ("Dockerfile", "gui_client.py"):
        shutil.copy2(REPO / "environment" / key, env)
    shutil.copy2(REPO / "task.toml", task)
    shutil.copy2(REPO / "tests/test.sh", task / "tests")
    shutil.copy2(HERE / "grade.py", task / "tests")
    (task / "tests/goal.json").write_text(json.dumps(dict(game=name, seed=seed, threshold=threshold)))
    (task / "instruction.md").write_text(
        f"Play {name} and reach a native score of at least {threshold} in a single round. "
        "Inspect the title screen for the controls. The game clock advances during GUI inputs "
        "and wait calls; it pauses while you reason. Stop once you achieve the target. "
        "You have 40 GUI calls. Use only the supplied game tools.", encoding="utf8")
    return task


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game")
    args = parser.parse_args()
    report = json.loads((HERE/"results.json").read_text())
    bundle = engine()
    selected = [r for r in report if r.get("qualified") and (not args.game or r["game"] == args.game)]
    if not selected:
        parser.error("No qualified matching task")
    for row in selected:
        materialize(row["game"], row["seed"], row["threshold"], bundle)
    print(f"Built {len(selected)} tasks in {BUILD}")
