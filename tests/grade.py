"""Read the current trial's protected live browser. Missing state is a verifier error."""
import json
import socket
from pathlib import Path

log = Path("/logs/verifier")
with socket.socket(socket.AF_UNIX) as sock:
    sock.settimeout(90)
    sock.connect("/run/webgame/state.sock")
    response = json.load(sock.makefile("rb"))
state = response["state"]
if state["phase"] == 2 and state["solved"] != 1:
    raise ValueError("Native Win state disagrees with TestWin")
counts = state["faces"]
if state["phase"] == 2 and (len(counts) != 6 or min(counts.values()) < 1):
    raise ValueError("Invalid face inventory in native Win scene")
reward = float(state["phase"] == 2 and state["solved"] == 1 and all(n == 9 for n in counts.values()))
(log / "state.json").write_text(json.dumps(state, indent=2))
(log / "reward.tmp").write_text(f"{reward:.1f}\n")
(log / "reward.tmp").replace(log / "reward.txt")
