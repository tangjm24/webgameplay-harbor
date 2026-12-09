"""Join per-game inspection notes, MCP captures and actual Harbor trial results."""
import csv
import json
from collections import Counter
from pathlib import Path

here=Path(__file__).resolve().parent
root=here.parents[1]
rows=[json.loads(l) for l in (here/"inventory.jsonl").read_text(encoding="utf8").splitlines()]
reviews=json.loads((here/"reviews.json").read_text(encoding="utf8"))
assert len(rows)==len({r["slug"] for r in rows})==100 and len(reviews)==20
categories={"accepted":"入选","entry":"未稳定进入有效操作","verifier":"原生判据或正反例待验","goal":"客观目标待定义"}
def read(p):return json.loads(p.read_text(encoding="utf8"))
def link(p,label):return f"[{label}]({p.relative_to(here).as_posix()})"
def last_frame(folder):
    frames=sorted(folder.glob("*.jpg"))
    return frames[-1] if frames else folder/"log.json"

lines=["# Y8 实测与 Harbor 验收","","100 款来自 100 个不同详情页，95 款来自官方分发目录前两页，另有 5 款定向样本。20 款按玩法和入口类型目的抽样。未抽中的 80 款保留在候选池。这里统计的是本轮发现和验收的产出，无法推算 Y8 全站通过率。","",
"## Harbor 实测","","| 游戏与任务 | 空跑 | 已知解 | 原生终态与原片 |","|---|---:|---:|---|"]
cloud={}
for game,prefix in [("2048","2048"),("rubik_s_cube_3d","cube")]:
    trials={}
    refs=[]
    for case in ["empty","known"]:
        d,=(root/"jobs"/f"y8-pilot-{prefix}-{case}").glob("*/result.json")
        trial=read(d)
        assert not trial.get("exception_info")
        v=d.parent/"verifier"
        reward=trial["verifier_result"]["rewards"]["reward"]
        assert reward==float(case=="known")==float((v/"reward.txt").read_text())
        trials[case]=dict(reward=reward,state=read(v/"state.json"),trial=d.parent.relative_to(root).as_posix())
        rel="../../"+d.parent.relative_to(root).as_posix()
        refs.extend([f"[{case} 状态]({rel}/verifier/state.json)",f"[{case} 录像]({rel}/verifier/gameplay.webm)"])
    cloud[game]=trials
    label="2048 · 经典模式得 8 分" if game=="2048" else "Rubik’s Cube 3D · 单步复原"
    lines.append(f"| {label} | 0 | 1 | {' · '.join(refs)} |")
(here/"harbor-results.json").write_text(json.dumps(cloud,indent=2)+"\n")
lines.extend(["","2048 的五次本地离线对照涵盖菜单空跑、游客开局静置、无效键、已知解与重放。见证在本地得 8，在云端得 20，两端都超过同一阈值。固定了随机数种子，跨平台终态仍有差异。魔方沿用已有游戏接入，固定开局为一次原生层转，空跑和正例使用相同任务包。正例经 GUI 选择两个格子完成逆转，原生判定六面各九格。两种见证均保存在宿主侧。","",
"## 20 款评分与分流","","P 可玩性，G 为 GUI 适配，Q 为任务质量，V 为原生验证，E 为扩题价值。各项 0–2，未知记 ?。有未知项时给出总分区间，未证实的硬门槛仍阻止入选。游戏介绍支持判断目标是否清楚，菜单按钮单独不能证实核心玩法。测试者为工具探针和基于画面的人工设计操作，本轮未跑模型。","",
"| 游戏 | P/G/Q/V/E | 总分或区间 | 去向与证据 |","|---|---|---:|---|"])
def stratum(row):
    controls=" ".join(row["controls"]).lower()
    if "flash" in [t.lower() for t in row["tags"]]: return "Flash 兼容性"
    if any(x in controls for x in ("drag","swipe","draw","rotate")):return "拖拽或旋转"
    if any(x in controls for x in ("move","drive","jump","flip","steer")):return "移动或时序"
    if any(x in controls for x in ("select","interact","click","tap","pick")):return "点选或通用交互"
    return "其他或未标明"
counts=Counter(stratum(r) for r in rows if r["slug"] in reviews)
fields=["slug","title","url","source","controls","stratum","stage","reason","P","G","Q","V","E","score_min","score_max","online_calls","offline_capture","offline_calls"]
with (here/"funnel.csv").open("w",newline="",encoding="utf-8-sig") as f:
    w=csv.DictWriter(f,fieldnames=fields)
    w.writeheader()
    for row in rows:
        slug=row["slug"]
        common={k:row[k] for k in fields[:4]}
        common["controls"]="/".join(row["controls"])
        common["stratum"]=group=stratum(row)
        if slug not in reviews:
            w.writerow(dict(**common,stage="留在候选池",reason=f"本轮 20 个名额中已抽测同组 {counts[group]} 款。该游戏未实测，质量待验。"))
            continue
        scores,category,reason=reviews[slug]
        runs=[here/"evidence"/slug/s for s in ["first","targeted","followup"]]
        online=sum(len(read(r/"log.json")["actions"]) for r in runs)
        offline=here/"evidence"/slug/"offline-har"
        if (offline/"log.json").exists():
            log=read(offline/"log.json")
            status=log.get("error","同源 HAR 隔离回放完成").splitlines()[0]
            offcalls=len(log["actions"])
            offline_link=link(last_frame(offline),"离线")
        else:
            assert slug in {"2048","rubik_s_cube_3d","paint_swipe_3d"}
            status="本地资源断网实测"
            offcalls=""
            offline_link=link(offline.parent/"offline","离线")
        binary=offline.parent/"offline-binary"
        if (binary/"log.json").is_file():
            offcalls+=len(read(binary/"log.json")["actions"])
            status+="；原始二进制离线复测"
            offline_link=link(last_frame(binary),"二进制离线复测")+" · "+offline_link
        low=sum(s for s in scores if s is not None)
        hi=low+2*scores.count(None)
        figure=f"{low}–{hi}" if hi!=low else str(low)
        w.writerow(dict(**common,stage=categories[category],reason=reason,**dict(zip("PGQVE",scores)),score_min=low,score_max=hi,online_calls=online,offline_capture=status,offline_calls=offcalls))
        score="/".join(str(s) if s is not None else "?" for s in scores)
        lines.append(f"| [{row['title']}]({row['url']}) | {score} | {figure} | **{categories[category]}**。{reason} {link(runs[-1]/'log.json','调用')} · {link(last_frame(runs[-1]),'末帧')} · {offline_link} |")
lines.extend(["","## 怎样复核","","[100 款采集记录](inventory.jsonl) · [全部 100 款逐项去向 CSV](funnel.csv) · [四次 Harbor Trial](harbor-results.json) · [私有 QA 操作见证](witness.json) · [评分量表](../y8-pipeline.md)","","每个被测游戏的 evidence 目录含三次独立冷启动的 MCP 逐步 JPEG、操作和请求日志。17 款额外试了首次加载阶段同源 GET 的 HAR 捕获，在新浏览器上下文回放，所有未收录请求直接失败。该探测能发现资源缺口；截止时间内只录到加载页或 SDK 缺失时，不能据此断言玩家真实环境不可玩。另外三款直接从磁盘版断网测试。","",
"复现入口为 collect.py、probe.py、offline_probe.py。2048 先运行 fetch_2048.py，再运行 prepare.py，对照 2048.sha256 校验资源。魔方运行 prepare_cube.py。组装的两个任务位于 build/y8-2048 和 build/y8-cube-one-turn；使用原 GUI Server 与 Harbor verifier 生命周期。未向外发布游戏资产。"])
counts=Counter(r[1] for r in reviews.values())
runs=["first","targeted","followup"]
calls=[sum(len(read(f)["actions"]) for f in here.glob(f"evidence/*/{run}/log.json")) for run in runs]
binary=list(here.glob("evidence/*/offline-binary/log.json"))
har=list(here.glob("evidence/*/offline-har/log.json"))
assert len(har)==17
summary=[
    "", "## 各阶段分母", "",
    f"100 个详情页进入候选池，20 款做实机探测，80 款留作候补。三轮在线 MCP 有效调用分别为 {calls[0]}、{calls[1]}、{calls[2]} 次，含截图和等待。",
    f"20 款都做了独立离线探测。3 款使用本地构建，17 款尝试同源 HAR 回放，其中 {len(binary)} 款另以原始 Unity 构建文件复核。HAR 的 WebAssembly 空响应会让本来可玩的游戏停在加载页，应以二进制复测的操作和末帧为准。",
    "20 款的主去向为"+"，".join(f"{categories[k]} {counts[k]} 款" for k in categories)+"。每款只计一次，额外障碍写在明细中。",
    "两个入选任务的空跑和已知解共四个独立 Trial。游戏级入选数、任务数、Trial 数分别为 2、2、4。",
]
(here/"README.md").write_text("\n".join(lines+summary)+"\n",encoding="utf8")

