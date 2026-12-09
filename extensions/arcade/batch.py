"""Build the complete two-adapter dataset from the vendored, pinned game sources."""
import argparse
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--chrome", help="Chromium executable (default: Playwright-managed Chromium)")
parser.add_argument("--workers", type=int, default=4)
args = parser.parse_args()
browser = ["--chrome", args.chrome] if args.chrome else []
for name, options in [
    ("qualify", [*browser,"--workers",str(args.workers),"--seeds","17","43"]),
    ("transfer", [*browser,"--workers",str(args.workers)]),
    ("factory", []),
    ("warehouse", [*browser,"--pairs","12"]),
    ("dataset", []),
]:
    subprocess.run([sys.executable,str(here/f"{name}.py"),*options],check=True)
