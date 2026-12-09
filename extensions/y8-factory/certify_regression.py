"""Join source discovery and browser evidence; fail on stale assets or an invalid near miss."""
import gzip
import json
from pathlib import Path
from regression_chain import settings,OUT
from source_judge import render,sha
from chain import ROLES

def inputs(actions):
    commands=[]
    for tool,args in actions:
        if tool in {"wait","screenshot"}:continue
        if tool=="click_sequence":commands.extend(("click",p["x"],p["y"]) for p in args["points"])
        else:commands.append((tool,args))
    return commands

def check(case):
    root,reader,_=settings(case);folder=OUT/case
    report=json.loads((folder/"source.json").read_text(encoding="utf8"))
    traces=json.loads((folder/"replay.json").read_text(encoding="utf8"))
    if report["status"] not in {"reader_candidate","source_identified_unbound"} or {c["role"] for c in report["citations"]}!=set(ROLES):
        raise ValueError(f"Incomplete source chain for {case}")
    for c in report["citations"]:
        name=c["file"]; path=root/name.split("#")[0];raw=path.read_bytes()
        if name.endswith("#gunzip.js"):
            if sha(raw)!=report["compressed_build_sha256"]:raise ValueError("Wrong compressed build")
            raw=gzip.decompress(raw)
        src=raw.decode("utf-8-sig","replace"); offset=c["offset"]
        if sha(raw)!=report["files"][name] or src[offset:offset+len(c["quote"])]!=c["quote"]:raise ValueError("Source mismatch")
    if case=="2048" and reader.read_text()!=render(report["binding"]):raise ValueError("Reader mismatch")
    scores={k:v["reward"] for k,v in traces.items()}
    if scores!={"empty":0,"near":0,"known":1,"repeat":1}:raise ValueError(f"Unexpected rewards: {scores}")
    near=inputs(traces["near"]["actions"]);positive=inputs(traces["known"]["actions"])
    if positive[:-1]!=near or inputs(traces["repeat"]["actions"])!=positive:raise ValueError("Input difference exceeds one")
    return dict(case=case,checks=scores,final_input=positive[-1],near=traces["near"]["states"][-1],
                known=traces["known"]["states"][-1],reader_sha256=sha(reader.read_bytes()),
                binding="generated" if case=="2048" else "existing pinned reader",anchors=report["anchors"])
if __name__=="__main__":
    rows=[check(case) for case in ("cube","sokoban","2048")]
    (OUT/"summary.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
    for r in rows:print(r["case"],r["checks"],r["final_input"])

