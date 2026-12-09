import json
import socket
from pathlib import Path

def reward(state,goal):
    if not isinstance(state,dict) or type(state.get("score")) is not int or state["score"]<0 or not isinstance(state.get("scene"),str):
        raise ValueError("Missing or invalid native score state")
    if state.get("engine")!=goal["engine"]:raise ValueError("Unexpected native state reader")
    return float(state["scene"]==goal["scene"] and state["score"]>=goal["threshold"])

if __name__=="__main__":
    log=Path("/logs/verifier")
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(90)
        sock.connect("/run/webgame/state.sock")
        state=json.load(sock.makefile("rb"))["state"]
    (log/"state.json").write_text(json.dumps(state))
    value=reward(state,json.loads(Path(__file__).with_name("goal.json").read_text()))
    (log/"reward.tmp").write_text(str(value)+"\n")
    (log/"reward.tmp").replace(log/"reward.txt")

