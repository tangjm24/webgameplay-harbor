"""Run one isolated reference trial; never include the fixture in the normal image."""
import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("case", choices=("empty", "solved"))
case = parser.parse_args().case
with tempfile.TemporaryDirectory() as tmp:
    task = Path(tmp) / ("rubik-" + case)
    task.mkdir()
    for name in ("task.toml", "instruction.md"):
        shutil.copy2(ROOT / name, task / name)
    for name in ("environment", "tests"):
        shutil.copytree(ROOT / name, task / name)
    if case == "solved":
        shutil.copy2(ROOT / "dev-tests/known_state.py", task / "environment/referee")
    import uuid
    job = f"verifier-{case}-{uuid.uuid4().hex[:8]}"
    subprocess.run(["harbor", "run", "-p", str(task), "-a", "nop", "-e", "modal",
                    "--job-name", job], cwd=ROOT, check=True)
    trial, = (ROOT / "jobs" / job).glob("*/result.json")
    result = json.loads(trial.read_text(encoding="utf-8"))
    if result.get("exception_info") or result["verifier_result"]["rewards"]["reward"] != float(case == "solved"):
        raise SystemExit(f"Unexpected trial result: {trial}")
    print(trial)
