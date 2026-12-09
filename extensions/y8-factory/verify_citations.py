"""Re-open cited bytes from a frozen catalog and independently verify each proposed chain."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from urllib.parse import urljoin
from source_judge import fetch,sha

def verify(item,out):
    cid=item["id"]
    result=json.loads((out/"results"/(cid+".json")).read_text(encoding="utf8"))
    if result["status"] not in {"admitted","source_identified_unbound","reader_candidate"}:return None
    report=json.loads((out/"source-reviews"/(cid+".json")).read_text(encoding="utf8"))
    evidence=[]
    for name in sorted({c["file"] for c in report["citations"]}):
        key=report["files"][name];archive=out/"cited-assets"/key
        entry=report.get("effective_entry",item["metadata"]["entry"])
        raw=archive.read_bytes() if archive.exists() else fetch(entry if name=="index.html" else urljoin(entry,name))
        if sha(raw)!=key:raise ValueError(f"Different source bytes for {cid}/{name}")
        text=raw.decode("utf-8-sig","replace")
        for c in report["citations"]:
            if c["file"]!=name:continue
            offset=c["offset"]
            if text[offset:offset+len(c["quote"])]!=c["quote"]:raise ValueError(f"Quote mismatch for {cid}/{name}")
            evidence.append(dict(role=c["role"],sha256=key,file=name,offset=offset))
        archive.write_bytes(raw)
    return dict(id=cid,evidence=evidence)
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("ledger",type=Path);ap.add_argument("out",type=Path);a=ap.parse_args()
    (a.out/"cited-assets").mkdir(exist_ok=True,parents=True)
    rows=[json.loads(l) for l in a.ledger.read_text(encoding="utf8").splitlines()]
    with ThreadPoolExecutor(max_workers=5) as pool:result=[r for r in pool.map(lambda x:verify(x,a.out),rows) if r]
    (a.out/"citation-audit.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("Verified",len(result),"source reports")

