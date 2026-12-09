"""Remove exactly one final input from a successful GUI trace; keep the settling time."""
from copy import deepcopy

def without_last_input(witness):
    actions=deepcopy(witness)
    for i in reversed(range(len(actions))):
        tool,args=actions[i]
        if tool in ("wait","screenshot","move"):continue
        if tool=="click_sequence" and len(args["points"])>1:
            point=args["points"].pop()
            actions.insert(i+1,["wait",{"ms":370+point["after_ms"]}])
        else:
            actions[i]=["wait",{"ms":max(400,args.get("duration_ms",0))}]
        return actions
    raise ValueError("Witness contains no gameplay input")

async def find_boundary(witness, episode, passed):
    """Handle delayed transitions. If the shortened trace still wins, shorten again."""
    full=deepcopy(witness)
    settle=[["wait",{"ms":1500}]]
    for _ in range(sum(1+len(a.get("points",[])) for _,a in witness)):
        shorter=without_last_input(full)
        near=await episode(shorter+settle)
        if not passed(near):
            known=await episode(full+settle)
            repeat=await episode(full+settle)
            if passed(known) and passed(repeat):
                return full+settle,near,known,repeat
            raise ValueError("Positive control was not repeatable at input boundary")
        full=shorter
    raise ValueError("No isolatable final input")

