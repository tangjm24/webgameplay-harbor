"""Inventory scene-object names as retrieval clues. Names never award a reward."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
from unity_flash import CAP,OUT,read,save

PATTERNS={
    "win_or_next":re.compile(r"victory|(?:^|[^a-z])win(?:$|screen|panel|text|popup|menu)|^(?:level|game|you)win|levelcomplete|levelpassed|nextlevel",re.I),
    "end_or_loss":re.compile(r"gameover|endpanel|resultpanel|gamesummary|timeup|defeat|level(?:failed|lost)|los(?:e|t)panel",re.I),
    "result_score":re.compile(r"(?:end|final|high|best|result)score|score(?:board|result)|leaderboard",re.I),
}
def collect(slug):
    tooling=OUT/"tooling/python"
    if tooling.exists():sys.path.insert(0,str(tooling))
    import UnityPy
    result={"id":slug,"labels":{k:[] for k in PATTERNS},"bundles":0}
    try:
        for url,asset in read(CAP/slug/"manifest.json").items():
            if not re.search(r"\.data(?:\.(?:unityweb|br|gz))?(?:\?|$)",url):continue
            data=(CAP/"assets"/asset["path"]).read_bytes()
            if hashlib.sha256(data).hexdigest()!=asset["sha256"]:raise ValueError("Archive hash mismatch")
            if not data.startswith(b"UnityWebData1.0\0"):continue
            off=20
            while off<struct.unpack_from("<I",data,16)[0]:
                p,n,k=struct.unpack_from("<III",data,off);off+=12+k
                if not data.startswith(b"UnityFS\0",p):continue
                env=UnityPy.load(data[p:p+n]);result["bundles"]+=1
                for obj in env.objects:
                    if obj.type.name!="GameObject":continue
                    name=obj.read().m_Name
                    compact=re.sub(r"[ _()-]","",name)
                    for category,pattern in PATTERNS.items():
                        if pattern.search(compact):
                            labels=result["labels"][category]
                            if len(labels)<60:labels.append(dict(name=name,object_id=obj.path_id,asset=obj.assets_file.name))
    except Exception as exc:result["error"]=str(exc)[:220]
    save(OUT/slug/"scene-leads.json",result)
    return result
def write_report(results):
    lines=["# Unity outcome discovery audit","","Scene-object labels can guide code retrieval. They do not establish reachability or earn a Harbor reward.","","| Game | Clue in scene data | Example object names | Previous source decision |","|---|---|---|---|"]
    for row in results:
        slug=row["id"];groups=row["labels"]
        selected=groups["win_or_next"] or groups["end_or_loss"]+groups["result_score"]
        stage="Win or next-level clue" if groups["win_or_next"] else "End or score clue" if selected else "No label matched"
        examples=", ".join(dict.fromkeys(v["name"] for v in selected))[:135]
        lines.append(f"| {slug} | {stage} | [{examples or 'scene inventory'}]({slug}/scene-leads.json) | [source decision]({slug}/static-result.json) |")
    (OUT/"outcome-audit.md").write_text("\n".join(lines)+"\n",encoding="utf8")

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--workers",type=int,default=4);args=ap.parse_args()
    ids=[r["id"] for r in read(OUT/"batch-results.json")["games"] if r["static"]["status"]=="static_incomplete"]
    with ProcessPoolExecutor(args.workers) as pool:results=list(pool.map(collect,ids))
    save(OUT/"scene-leads.json",results)
    write_report(results)
    print("inventoried",len(results),"errors",sum("error" in r for r in results),"with bundles",sum(r["bundles"]>0 for r in results))
    for group in PATTERNS:print(group,sum(bool(r["labels"][group]) for r in results))

