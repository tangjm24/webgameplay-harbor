"""Separate actual missing entry scripts from unproved semantics in a partial source scan."""
import argparse
from collections import Counter
import json
from pathlib import Path
from urllib.parse import urlsplit
import re

LABELS={
    "unity_loader_no_proven_chain":"已读到 Unity 加载器，尚未定位玩法证据链",
    "referenced_script_missing":"入口引用的本地脚本未完整取得",
    "chain_insufficient_partial_capture":"入口脚本已取到，扫描不完整，未能证实三段源码",
    "chain_insufficient":"已扫描源码，未能证实三段源码",
    "chain_unsubstantiated":"模型提出候选，逐字引文或角色校验未通过",
    "external_completion_only":"完成位置指向广告或排行榜接口",
    "source_identified_unbound":"三段候选引文通过校验，缺少受支持的运行时读取方式",
    "admitted":"通过 Harbor 空跑和正例",
}

def category(row,review,item):
    status=row["status"]
    if status not in {"source_insufficient","source_fetch_incomplete","unity_loader_insufficient"}:return status
    files={n.lower() for n in review["files"]}
    scripts=[urlsplit(s).path.lower().lstrip("./") for s in item["validation"].get("scripts",[]) if not urlsplit(s).netloc]
    if any(f.endswith(".loader.js") for f in files):return "unity_loader_no_proven_chain"
    expected=[s for s in scripts if not re.search(r"adsbeta|ad[s-]?sdk|gamebreak|jquery|prevent-keys|analytics",s)]
    if any(s not in files for s in expected):return "referenced_script_missing"
    if review["missing"]:return "chain_insufficient_partial_capture"
    return "chain_insufficient"

def summarize(ledger,out):
    original=[json.loads(line) for line in ledger.read_text(encoding="utf8").splitlines()]
    rows=[];counts=Counter()
    for item in original:
        rec=json.loads((out/"results"/(item["id"]+".json")).read_text(encoding="utf8"))
        report_path=out/"source-reviews"/(item["id"]+".json")
        review=json.loads(report_path.read_text(encoding="utf8")) if report_path.exists() else {}
        rec["category"]=category(rec,review,item)
        counts[rec["category"]]+=1
        rec["missing"]=review.get("missing",[])
        rec["judge_calls_in_final_review"]=len(review.get("passes",[]))
        rows.append(rec)
    if len({r["id"] for r in rows})!=len(original):raise ValueError("Catalog coverage mismatch")
    (out/"outcomes.jsonl").write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows),encoding="utf8")
    stats=dict(total=len(rows),admitted=counts.get("admitted",0),categories=counts,
               completed_source_reviews=sum(r["judge_calls_in_final_review"]>0 for r in rows),
               cases={k:[r["id"] for r in rows if r["category"]==k][:5] for k in counts})
    (out/"outcomes.json").write_text(json.dumps(stats,indent=2,ensure_ascii=False),encoding="utf8")
    lines=["# 固定 Y8 候选池复测", "",
           f"共 {len(rows)} 款，Harbor 验收通过 {stats['admitted']} 款。三款已有回归单独计数。", "",
           "| 停止阶段或结果 | 游戏数 |","|---|---:|"]
    for key,n in counts.most_common():lines.append(f"| {LABELS.get(key,key)} | {n} |")
    lines.extend(["","## 逐款去向",""])
    for key,n in counts.most_common():
        lines.extend([f"### {LABELS.get(key,key)}（{n} 款）",""])
        for r in rows:
            if r["category"]!=key:continue
            slug=r["id"]
            evidence=f" · [模型引文](source-reviews/{slug}.json)" if r["judge_calls_in_final_review"] else ""
            lines.append(f"- [{slug}](results/{slug}.json){evidence}")
        lines.append("")
    (out/"report.md").write_text("\n".join(lines),encoding="utf8")
    return stats
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("ledger",type=Path);ap.add_argument("out",type=Path);a=ap.parse_args()
    print(json.dumps(summarize(a.ledger,a.out),ensure_ascii=False,indent=2))

