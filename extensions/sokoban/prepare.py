"""Assemble a standalone Harbor task using the same browser and GUI runtime as the cube."""
import hashlib
import shutil
from pathlib import Path

here = Path(__file__).resolve().parent
repo = here.parents[1]
task = repo / "build" / "sokoban"
env = task / "environment"
referee = env / "referee"
referee.mkdir(parents=True, exist_ok=True)
(task / "tests").mkdir(exist_ok=True)
for name in ("Dockerfile", "gui_client.py"):
    shutil.copy2(repo / "environment" / name, env / name)
for name in ("session.py", "gui.py", "start.sh"):
    shutil.copy2(repo / "environment/referee" / name, referee / name)
shutil.copy2(here / "environment/native.js", referee)
shutil.copy2(here / "environment/assets.sha256", referee)
for line in (referee / "assets.sha256").read_text().splitlines():
    digest, name = line.split("  ", 1)
    source = here / "environment/game" / name
    if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Asset checksum mismatch: {name}")
    dest = env / "game" / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, dest)
shutil.copy2(repo / "tests/test.sh", task / "tests")
shutil.copy2(here / "grade.py", task / "tests")
shutil.copy2(repo / "task.toml", task)
shutil.copy2(here / "instruction.md", task)
print(task)
