"""Grade the native first-level transition from the protected live session."""
import json
import socket
from pathlib import Path

log = Path("/logs/verifier")
with socket.socket(socket.AF_UNIX) as sock:
    sock.settimeout(90)
    sock.connect("/run/webgame/state.sock")
    state = json.load(sock.makefile("rb"))["state"]

level = state["levelId"]
if type(level) is not int or level not in (1, 2, 3, 4):
    raise ValueError(f"Unexpected native level: {state}")
if level in (1, 2) and state["targets"] != {1: 1, 2: 3}[level]:
    raise ValueError(f"Native level is not fully initialized: {state}")
events = json.loads((log / "input-events.json").read_text())
if level > 1 and not events.get("keydown"):
    raise ValueError("Native advancement without keyboard evidence")
(log / "state.json").write_text(json.dumps(state, indent=2))
(log / "reward.tmp").write_text(f"{float(level > 1):.1f}\n")
(log / "reward.tmp").replace(log / "reward.txt")
