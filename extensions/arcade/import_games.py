"""Import MIT game scripts from pinned upstream git objects without running them."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = {
    "crisp-game-lib": "4df7621bdacd97e6f66ce481902d2188d02b9930",
    "crisp-game-lib-12-games": "8c71950c93008235a7e63401aba66cbb67d82421",
    "crisp-game-lib-11-games": "6fea4eefe2deaa42706051d96a04ec9e36104696",
}


def import_games(checkouts):
    assets = HERE / "assets"
    assets.mkdir(exist_ok=True)
    games = {}
    seen = set()
    for (repo, revision), checkout in zip(SOURCES.items(), checkouts, strict=True):
        def read(name):
            return subprocess.check_output(["git", "-C", checkout, "show", f"{revision}:{name}"])

        (assets / f"{repo}-LICENSE.txt").write_bytes(read("LICENSE.txt"))
        if repo == "crisp-game-lib":
            (assets / "bundle.js").write_bytes(read("docs/bundle.js"))
        names = subprocess.check_output(["git", "-C", checkout, "ls-tree", "-r",
                                         "--name-only", revision, "docs"], text=True).splitlines()
        for path in names:
            parts = path.split("/")
            if len(parts) != 3 or parts[2] != "main.js":
                continue
            name = parts[1]
            if name.startswith(("_", "ref_")) or name in games:
                continue
            body = read(path)
            digest = hashlib.sha256(body).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            dest = assets / "games" / f"{name}.js"
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(body)
            games[name] = {"repo": repo, "commit": revision, "path": path, "sha256": digest}
    (HERE / "catalog.json").write_text(json.dumps(games, indent=2, sort_keys=True)+"\n", encoding="utf8")
    print(f"{len(games)} distinct candidate scripts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkouts", nargs=len(SOURCES), type=Path)
    import_games(parser.parse_args().checkouts)
