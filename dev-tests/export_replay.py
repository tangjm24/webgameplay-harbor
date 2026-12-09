"""Export a condensed, annotated MP4 from a Rubik Harbor trial's real browser recording."""
import argparse
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def stamp(seconds):
    return f"{int(seconds)//60:02}:{seconds%60:04.1f}"


def features(frame):
    small = cv2.resize(frame, (66, 51), interpolation=cv2.INTER_AREA)
    timer = cv2.cvtColor(frame[20:68, 470:630], cv2.COLOR_BGR2GRAY)
    timer = cv2.resize(timer, (80, 24), interpolation=cv2.INTER_AREA)
    return small, timer


def describe(action):
    a = action["args"]
    tool = action["tool"]
    button = {"left": "左键", "right": "右键", "middle": "中键"}.get(a.get("button"), "")
    if tool == "click":
        return f"{button}点击  ({a['x']}, {a['y']})    ·    按住 {a['hold_ms']} ms"
    if tool == "drag":
        return f"{button}拖动  ({a['x']}, {a['y']}) → ({a['end_x']}, {a['end_y']})    ·    {a['duration_ms']} ms"
    if tool == "click_sequence":
        if len(a["points"]) > 4:
            return f"连续左击 {len(a['points'])} 次    ·    圆圈旁的编号表示点击顺序"
        return f"连续左击 {len(a['points'])} 次    ·    " + " → ".join(f"({p['x']},{p['y']})" for p in a['points'])
    if tool == "wait":
        return f"等待 {a['ms']/1000:g} 秒，观察动画"
    if tool == "key_press":
        return f"按键并释放   {a['key']}"
    if tool in {"key_down", "key_up"}:
        return f"{'按住' if tool == 'key_down' else '释放'}按键   {a['key']}"
    if tool == "scroll":
        return f"滚动鼠标滚轮    ·    水平 {a['dx']}，垂直 {a['dy']}"
    if tool == "screenshot":
        return "截取当前游戏画面"
    if tool == "move":
        return f"移动鼠标到  ({a['x']}, {a['y']})"
    return f"{tool}   {a}"


def markers(frame, action):
    args = action["args"]
    if "points" in args:
        points = [(p["x"], p["y"]) for p in args["points"]]
    elif "x" in args:
        points = [(args["x"], args["y"])]
    else:
        return
    color = (78, 222, 255)
    if "end_x" in args:
        for thickness, ink in [(7, (25, 25, 25)), (3, color)]:
            cv2.arrowedLine(frame, points[0], (args["end_x"], args["end_y"]), ink,
                            thickness, cv2.LINE_AA, tipLength=0.075)
    for (x, y) in dict.fromkeys(points):
        cv2.circle(frame, (x, y), 15, (24, 24, 24), 5, cv2.LINE_AA)
        cv2.circle(frame, (x, y), 15, color, 2, cv2.LINE_AA)
        if len(points) > 1:
            label = ",".join(str(i) for i, pt in enumerate(points, 1) if pt == (x, y))
            cv2.putText(frame, label, (x+16, y-12), 0, .65, (20,20,20), 5, cv2.LINE_AA)
            cv2.putText(frame, label, (x+16, y-12), 0, .65, color, 2, cv2.LINE_AA)


def export(trial, out, ffmpeg, font):
    actions = [json.loads(line) for line in (trial/"agent/actions.jsonl").read_text().splitlines()]
    src = trial/"verifier/gameplay.webm"
    result = json.loads((trial/"result.json").read_text())
    info = result["agent_info"]
    model = info["model_info"]["name"]
    harness = {"claude-game": "Claude Code", "codex-game": "Codex", "kimi-game": "Kimi Code"}.get(info["name"], info["name"])
    title = f"{model}  /  {harness}"
    end_time = datetime.fromisoformat(result["verifier"]["started_at"].replace("Z","+00:00")).timestamp()
    reward = (trial/"verifier/reward.txt").read_text().strip()
    video = cv2.VideoCapture(str(src))
    fps = video.get(cv2.CAP_PROP_FPS)
    small, timers, changes = [], [], []
    count = 0
    stride = max(1, round(fps/5))
    previous = None
    while video.grab():
        if count % stride == 0:
            ok, frame = video.retrieve()
            if not ok: raise ValueError("Undecodable source frame")
            rgb, timer = features(frame)
            # Omit the timer, corner buttons and WebGL footer from activity detection.
            board = cv2.resize(frame[90:790, 110:995], (180, 140), interpolation=cv2.INTER_AREA)
            changes.append(previous is not None and np.count_nonzero(
                np.max(cv2.absdiff(board, previous), axis=2) > 22) >= 35)
            previous = board
            small.append(rgb)
            timers.append(timer)
        count += 1
    video.release()
    duration = count/fps
    times = np.arange(len(small))*stride/fps
    small, timers = np.asarray(small), np.asarray(timers)
    relative = np.array([a["finished"] - end_time for a in actions])
    # Fit the two clocks from the actual returned JPEGs; host RPC timestamps include latency.
    def match(i, prediction, radius):
        shot = cv2.imdecode(np.fromfile(trial/"agent"/actions[i]["frame"], np.uint8), cv2.IMREAD_COLOR)
        rgb, timer = features(shot)
        ix = np.where(abs(times-prediction) <= radius)[0]
        if not len(ix): raise ValueError("No matching source interval")
        a = np.abs(small[ix].astype(np.int16)-rgb).mean(axis=(1,2,3))
        b = np.abs(timers[ix].astype(np.int16)-timer).mean(axis=(1,2))
        return times[ix[np.argmin(a+b*.55+abs(times[ix]-prediction)*.035)]]
    agent_start = datetime.fromisoformat(result["agent_execution"]["started_at"].replace("Z","+00:00")).timestamp()
    rate = min(1., duration/(end_time-agent_start))
    rough = np.array([match(i,duration+rate*r,45) for i,r in enumerate(relative)])
    slopes = [(rough[j]-rough[i])/(relative[j]-relative[i])
              for i in range(len(actions)) for j in range(i+1,len(actions))
              if relative[j]-relative[i]>60 and rough[j]>rough[i]]
    slope = np.median(slopes) if slopes else rate
    offset = np.median(rough-slope*relative)
    anchors = [match(i,offset+slope*r,12) for i,r in enumerate(relative)]
    windows = []
    for a,end in zip(actions,anchors):
        start = end-(a["finished"]-a["started"])*slope
        windows.append((max(0,start-.35), min(duration,end+.6)))
    # Keep all action windows (even when an input has no visible effect), animated
    # intervals outside them, and the actual ending. Play retained frames at 1x.
    keep = np.zeros(count, dtype=bool)
    def retain(start,end):
        keep[max(0,int(start*fps)):min(count,int(np.ceil(end*fps)))] = True
    for start,end in windows: retain(start-.35,end+.55)
    for t,changed in zip(times,changes):
        if changed and t>=windows[0][0]: retain(t-.42,t+.50)
    retain(duration-2,duration)
    boundaries = np.diff(np.r_[False,keep,False].astype(int))
    ranges = list(zip(np.where(boundaries==1)[0],np.where(boundaries==-1)[0]))
    out.mkdir(parents=True,exist_ok=True)
    target=out/"gui-review.mp4"
    temp=out/"gui-review.partial.mp4"
    w,h=1100,850
    footer=114
    cmd=[ffmpeg,"-hide_banner","-loglevel","error","-y","-f","rawvideo","-pix_fmt","bgr24",
         "-s",f"{w}x{h+footer}","-r",str(fps),"-i","-","-an","-c:v","libx264","-preset","veryfast",
         "-crf","20","-pix_fmt","yuv420p","-movflags","+faststart",str(temp)]
    big=ImageFont.truetype(font,27)
    little=ImageFont.truetype(font,20)
    footers={}
    def panel(idx):
        if idx not in footers:
            im=Image.new("RGB",(w,footer),(18,29,42))
            d=ImageDraw.Draw(im)
            if idx>=0:
                a=actions[idx]
                head=f"{title}    /    GUI {a['step']:02d} · {a['tool']}"
                label=describe(a)
            elif idx==-2:
                head=f"{title}    /    最终画面"
                label=f"Verifier 得分  {reward}"
            else:
                head=f"{title}    /    游戏画面"
                label="观察界面变化"
            d.text((24,11),head,font=little,fill=(103,222,204))
            d.text((24,51),label,font=big,fill=(246,248,251))
            footers[idx]=np.array(im)[:,:,::-1].copy()
        return footers[idx].copy()
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
    video=cv2.VideoCapture(str(src))
    written=0
    mapped={}
    try:
        for i in range(count):
            if not video.grab(): raise ValueError("Source ended early")
            if not keep[i]: continue
            ok,frame=video.retrieve()
            if not ok: raise ValueError("Missing retained frame")
            t=i/fps
            idx=next((j for j,(l,r) in enumerate(windows) if l<=t<=r),-1)
            if idx>=0:
                markers(frame,actions[idx])
                mapped.setdefault(idx,written/fps)
            elif t>=duration-2: idx=-2
            strip=panel(idx)
            cv2.putText(strip,"SOURCE  "+stamp(t),(845,36),cv2.FONT_HERSHEY_SIMPLEX,.69,
                        (221,226,233),1,cv2.LINE_AA)
            proc.stdin.write(np.vstack((frame,strip)).tobytes())
            written+=1
    finally:
        video.release()
        proc.stdin.close()
        status=proc.wait()
    if status or len(mapped)!=len(actions): raise RuntimeError("Incomplete export")
    temp.replace(target)
    audit={"original_seconds":duration,"review_seconds":written/fps,"fps":fps,
           "kept_ranges_source_seconds":[[a/fps,b/fps] for a,b in ranges],
           "actions":[{"step":a["step"],"source_anchor":round(anchors[i],2),
                       "review_start":mapped[i],"label":describe(a)} for i,a in enumerate(actions)]}
    (out/"timeline.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"{target}: {duration:.2f}s -> {written/fps:.2f}s; {len(mapped)} actions")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("trial",type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--ffmpeg",default=shutil.which("ffmpeg") or "ffmpeg")
    parser.add_argument("--font",default="C:/Windows/Fonts/msyh.ttc")
    args=parser.parse_args()
    export(args.trial,args.out or args.trial/"review",args.ffmpeg,args.font)
