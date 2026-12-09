"""Score the current board of the protected original Construct 2 session."""
import json
import socket
from pathlib import Path
log=Path("/logs/verifier")
with socket.socket(socket.AF_UNIX) as sock:
    sock.settimeout(90)
    sock.connect("/run/webgame/state.sock")
    state=json.load(sock.makefile("rb"))["state"]
if state["layout"] not in ("Menu","Game") or type(state["score"]) is not int or state["score"]<0:
    raise ValueError(f"Unexpected native 2048 state {state}")
events=json.loads((log/"input-events.json").read_text())
won=state["layout"]=="Game" and state["score"]>=8
if won and not (events.get("keydown") or events.get("mouseup")):raise ValueError("Missing GUI events")
(log/"state.json").write_text(json.dumps(state,indent=2))
(log/"reward.tmp").write_text(f"{float(won):.1f}\n")
(log/"reward.tmp").replace(log/"reward.txt")
