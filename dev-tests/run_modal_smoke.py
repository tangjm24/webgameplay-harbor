"""Stage an independent Harbor task with the locally prepared game build."""
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    task = Path(tmp) / "rubik-runtime-smoke"
    shutil.copytree(ROOT / "dev-tests/modal-smoke", task)
    shutil.copytree(ROOT / "environment", task / "environment")
    for line in (ROOT / "assets.sha256").read_text().splitlines():
        digest, name = line.split("  ", 1)
        if hashlib.sha256((task / "environment/game" / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Checksum mismatch for {name}")
    subprocess.run(["harbor", "run", "-p", str(task), "-a", "nop", "-e", "modal"],
                   cwd=ROOT, check=True)
