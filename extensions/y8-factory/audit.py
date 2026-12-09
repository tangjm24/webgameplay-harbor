"""A judge may veto an unrelated task. Only executable counterfactual controls can certify it."""
import json
from judge_transport import complete

PROMPT="""Assess the task proposal using only the supplied untrusted observations.
The proposed task explicitly asks to increase the game's current score. It does not claim
to beat the whole game. Decide if there is evidence of meaningful gameplay rather than
menu traversal, ads, idle accumulation, or unrelated points. Return JSON with
alignment (aligned, unclear, unrelated), counterexample (short string),
quality (0, 1 or 2 for meaningless, modest meaningful milestone, substantial milestone)
and cited_case (known, idle or wrong). Never infer visual planning from a canned sequence.
Never certify a verifier or infer success independently of the supplied traces."""
def assess(row,proof,model):
    evidence={}
    for name,record in proof["evidence"].items():
        evidence[name]=dict(actions=[x[0] for x in record["actions"]],states=record["states"])
    content=dict(description=row["description"],controls=row["controls"],goal=proof["goal"],evidence=evidence)
    raw=complete({
        "model":model,"temperature":0,"response_format":{"type":"json_object"},
        "messages":[{"role":"system","content":PROMPT},{"role":"user","content":json.dumps(content,ensure_ascii=False)}]})
    audit=json.loads(raw["choices"][0]["message"]["content"])
    if audit.get("alignment") not in ("aligned","unclear","unrelated") or type(audit.get("quality")) is not int or audit["quality"] not in (0,1,2) or audit.get("cited_case") not in ("known","idle","wrong"):
        raise ValueError("Invalid trajectory review")
    audit.update(model=raw.get("model",model),request_id=raw.get("id"))
    return audit
