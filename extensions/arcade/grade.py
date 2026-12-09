import json
import math
import socket
from pathlib import Path


def reward(state, goal):
    if (state["game"], state["seed"]) != (goal["game"], goal["seed"]):
        raise ValueError("Wrong game or seed in the live session")
    if state["phase"] not in {"title", "inGame", "gameOver", "gameClear"}:
        raise ValueError(f"Unexpected native phase {state['phase']}")
    if type(state["played"]) is not bool or not math.isfinite(state["peak"]):
        raise ValueError("Invalid native status or score")
    return float(state["played"] and state["peak"] >= goal["threshold"])


if __name__ == "__main__":
    log = Path("/logs/verifier")
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(90)
        sock.connect("/run/webgame/state.sock")
        state = json.load(sock.makefile("rb"))["state"]
    goal = json.loads(Path(__file__).with_name("goal.json").read_text())
    value = reward(state, goal)
    (log/"state.json").write_text(json.dumps(state, indent=2))
    (log/"reward.tmp").write_text(f"{value:.1f}\n")
    (log/"reward.tmp").replace(log/"reward.txt")
