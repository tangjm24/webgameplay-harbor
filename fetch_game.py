"""Prepare the original Unity web build for local use (requires curl)."""
import hashlib
import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEST = ROOT / "environment" / "game"
MANIFEST = ROOT / "assets.sha256"
BASE = "https://game317361.konggames.com/gamez/0031/7361/live/"
CONFIG = "Build/RubiksWGL_build.json"
ENTRY = "index.html?key=y8&value=default"


def fetch(resource):
    name = resource.split("?")[0]
    target = DEST / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        partial = Path(temp.name)
    try:
        subprocess.run(["curl", "-fsSL", "--retry", "4", "--retry-all-errors", "--max-time", "120",
                        BASE + resource, "-o", str(partial)], check=True)
        digest = hashlib.sha256(partial.read_bytes()).hexdigest()
        if expected and expected.get(name) != digest:
            raise ValueError(f"Unexpected checksum for {name}")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return name, digest


if __name__ == "__main__":
    expected = {}
    if MANIFEST.exists():
        for line in MANIFEST.read_text().splitlines():
            digest, name = line.split("  ", 1)
            expected[name] = digest
    results = dict([fetch(CONFIG)])
    config = json.loads((DEST / CONFIG).read_bytes())
    resources = [ENTRY, "Build/UnityLoader.js"]
    resources.extend("Build/" + config[k] for k in
                     ("dataUrl", "asmCodeUrl", "asmMemoryUrl", "asmFrameworkUrl"))
    template = ["favicon.ico", "style.css", "UnityProgress.js", "webgl-logo.png",
                "fullscreen.png"]
    template.extend(f"{part}.{theme}.png" for theme in ("Light", "Dark")
                    for part in ("progressLogo", "progressEmpty", "progressFull"))
    resources.extend("TemplateData/" + name for name in template)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results.update(pool.map(fetch, resources))
    if expected and results != expected:
        raise ValueError("Asset inventory changed")
    if not expected:
        MANIFEST.write_text("".join(f"{results[n]}  {n}\n" for n in sorted(results)))
    print(f"{len(results)} assets ready in {DEST}")
