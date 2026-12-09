"""Join the fixed cohort with offline evidence and source reviews from the same capture."""
import argparse
import os
import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit, unquote
from chain import review, external_completion
from observation_plan import generate

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build/y8-offline-screen"
CAT = OUT / "catalog"
def read(path):
    return json.loads(path.read_text(encoding="utf8"))
def write(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")

def source(row):
    folder = OUT / row["id"]
    dest = CAT / "source-reviews" / (row["id"] + ".json")
    if dest.exists() and read(dest).get("inventory_version")==2:
        return
    base = urlsplit(row["metadata"]["entry"])
    files = {}
    binary = []
    inventory = {}
    for url, asset in read(folder/"manifest.json").items():
        loc = urlsplit(url)
        if loc.netloc != base.netloc:
            continue
        name = unquote(loc.path.removeprefix(base.path.rstrip("/") + "/"))
        if loc.path.rstrip("/") == base.path.rstrip("/"):
            name = "index.html"
        if re.search(r"\.(data|wasm|unityweb)(\.|$)", name, re.I):
            binary.append(name)
        inventory[name] = {"sha256":asset["sha256"],"bytes":asset["bytes"]}
        logical_name = re.sub(r"\.(gz|br)$","",name,flags=re.I)
        if re.search(r"\.(js|mjs|html|cs|ts|json)$", logical_name, re.I) and asset["bytes"] < 20_000_000:
            raw = (OUT/"assets"/asset["path"]).read_bytes()
            if raw[:2] == bytes.fromhex("1f8b"):
                import gzip
                raw = gzip.decompress(raw)
            try:raw.decode("utf-8-sig")
            except UnicodeDecodeError:continue
            files[logical_name] = raw
    try:
        report = review(files, os.environ.get("Y8_JUDGE_MODEL","deepseek-flash"))
        report.update(binary_artifacts=binary, inventory_version=2, inventory=inventory)
        for c in report["citations"]:
            name = c["file"]
            blob = CAT / "cited-assets" / report["files"][name]
            blob.parent.mkdir(exist_ok=True, parents=True)
            blob.write_bytes(files[name])
        write(dest, report)
        if report["status"] in ("reader_candidate","source_identified_unbound"):
            try:
                generate(CAT,row["id"],report["proposal"]["explanation"],folder/"plan.json")
            except Exception as exc:
                write(folder/"plan-error.json", {"error":str(exc)[:400]})
    except Exception as exc:
        write(folder/"source-error.json", {"error":str(exc)[:400]})

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--review",action="store_true")
    args=parser.parse_args()
    rows=[json.loads(l) for l in (ROOT/"build/y8-factory-run/ledger.jsonl").read_text(encoding="utf8").splitlines()]
    ledger=[]
    for row in rows:
        folder=OUT/row["id"]
        r=read(folder/"result.json") if (folder/"result.json").exists() else {}
        ledger.append(dict(id=row["id"],entry=row["metadata"]["entry"],status=r.get("status","pending"),
            reason=r.get("error") or r.get("comparison",{}).get("reason") or next((d.get("why","") for d in reversed(r.get("decisions",[]))),""),
            rubric={k:r["comparison"].get(k) for k in ("gui","goal","feedback")} if r.get("comparison") else None,
            assets=r.get("assets"),missing=r.get("missing"),fetch_errors=r.get("fetch_errors"),source_status=None))
    if args.review:
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(source,[r for r,l in zip(rows,ledger) if l["status"]=="offline_playable"]))
    for item in ledger:
        slug=item["id"]; dest=CAT/"source-reviews"/(slug+".json")
        if dest.exists() and read(dest).get("inventory_version")==2:
            report=read(dest)
            item["source_status"]="external_completion_only" if report["status"] in {"source_identified_unbound","reader_candidate","external_completion_only"} and external_completion(report["citations"]) else report["status"]
        elif (OUT/slug/"source-error.json").exists():item["source_status"]="review_error"
        item["observation_plan"]=(OUT/slug/"plan.json").exists()
        native=OUT/slug/"native-test"
        item["native_controls"]=read(native/"qualified.json")["scores"] if (native/"qualified.json").exists() else None
        item["native_error"]=read(native/"failed.json").get("error") if (native/"failed.json").exists() else None
        item["harbor"]={f.parent.name:read(f) for f in (native/"harbor").glob("*/summary.json")}

    (OUT/"ledger.jsonl").write_text("".join(json.dumps(item,ensure_ascii=False)+"\n" for item in ledger),encoding="utf8")
    summary=dict(total=len(rows),offline=dict(Counter(item["status"] for item in ledger)),source=dict(Counter(item["source_status"] for item in ledger if item["source_status"])),breakpoint_plans=sum(i["observation_plan"] for i in ledger))
    summary["native_verified"]=sum(bool(i["native_controls"]) for i in ledger)
    summary["harbor_admitted"]=sum(any(s["admitted"] for s in i["harbor"].values()) for i in ledger)
    eligible=[i for i in ledger if i["status"]=="offline_playable" and i["source_status"]]
    summary["source_insufficient_with_unity_wasm"]=sum(bool(read(CAT/"source-reviews"/(i["id"]+".json")).get("binary_artifacts")) and "/unity_webgl/" in i["entry"] for i in eligible if i["source_status"]=="source_insufficient")
    summary["explicit_blacklist_frame"]=sum("blacklist" in i["reason"].lower() for i in ledger if i["status"]=="visible_block")
    write(OUT/"summary.json",summary)
    lines=["# Y8 offline screening", "", f"Frozen cohort: {len(rows)}. Pending: {summary['offline'].get('pending',0)}.",
           "", "The visual judge uses Qwen3.8-Flash on Paratera. It compares an action, an idle control and an independent replay in separate local browser contexts. Scores on GUI, goal and feedback each range from 0 to 2. Source review uses DeepSeek-V4.1-Flash on Paratera and requires exact source citations for initialization, trigger and completion.",
           "", "## Current counts", "", "| Stage | Status | Games |","|---|---|---:|"]
    lines.extend(f"| {stage} | {label} | {n} |" for stage in ("offline","source") for label,n in summary[stage].items())
    lines.append(f"| Runtime | Four native controls passed | {summary['native_verified']} |")
    lines.append(f"| Harbor | Four scored trials with recordings | {summary['harbor_admitted']} |")
    for item in ledger:
        if item['native_controls']:
            slug=item['id']
            lines.extend(["",f"**{slug}** has [native controls]({slug}/native-test/runtime.json)."])
            for provider,v in item["harbor"].items():
                lines.append(f"Harbor {provider}: [trial results]({slug}/native-test/harbor/{provider}/summary.json).")
    lines.extend(["","## Per-game evidence","","| Game | Offline status | GUI / goal / feedback | Source status | Evidence |","|---|---|---|---|---|"])
    for item in ledger:
        slug=item["id"];rubric=item["rubric"]
        score=" / ".join(str(rubric[k]) for k in ("gui","goal","feedback")) if rubric else ""
        reason=item["reason"].replace("|","/").replace("\n"," ")
        proof=f"[probe]({slug}/result.json)" if item["status"]!="pending" else ""
        src=f"[{item['source_status']}](catalog/source-reviews/{slug}.json)" if (CAT/"source-reviews"/(slug+".json")).exists() else ""
        lines.append(f"| {slug} | {item['status']} | {score} | {src} | {proof} {reason} |")
    (OUT/"report.md").write_text("\n".join(lines)+"\n",encoding="utf8")
    print(json.dumps(summary))
if __name__=="__main__":
    main()

