"""Bind read-only singleton state using IL2CPP metadata and selected WebAssembly function bodies."""
import argparse
import hashlib
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor
from judge_transport import complete

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/"build/y8-wasm"
CAP=ROOT/"build/y8-offline-screen"
DUMP=OUT/"dumper/Il2CppDumper.dll"
WABT=OUT/"tooling/node_modules/wabt/bin/wasm-objdump"

def read(p):return json.loads(p.read_text(encoding="utf8"))
def save(p,v):p.write_text(json.dumps(v,indent=2,ensure_ascii=False),encoding="utf8")
def leb(n):
    b=bytearray()
    while n>=128:b.append((n&127)|128);n>>=7
    return bytes(b)+bytes([n])
def take(buf,p):
    n=0;shift=0
    while True:
        x=buf[p];p+=1;n|=(x&127)<<shift
        if x<128:return n,p
        shift+=7
def wasm_sections(b):
    i=8
    while i<len(b):
        typ=b[i];size,i=take(b,i+1);yield typ,i,size;i+=size
def section(n,b):return bytes([n])+leb(len(b))+b

def ask(folder,stage,system,data):
    req=folder/(stage+"-input.json");save(req,data)
    response=complete(dict(model=os.environ["Y8_JUDGE_MODEL"],messages=[dict(role="system",content="Respond in JSON. "+system),dict(role="user",content=json.dumps(data,ensure_ascii=False))],response_format={"type":"json_object"}),source=True)
    obj=json.loads(response["choices"][0]["message"]["content"])
    save(folder/(stage+".json"),dict(model=response["model"],id=response["id"],effort="max",usage=response.get("usage"),thinking_observed=bool(response["choices"][0]["message"].get("reasoning_content")),proposal=obj))
    return obj

def unpack_asset(path):
    raw=path.read_bytes()
    if raw.startswith(b"\x1f\x8b"):
        return gzip.decompress(raw)
    if b"UnityWeb Compressed Content (brotli)" in raw[:80]:
        return subprocess.check_output(["node","-e",
            "process.stdout.write(require('zlib').brotliDecompressSync(require('fs').readFileSync(process.argv[1])))",str(path)],timeout=90)
    return raw

def prepare(slug):
    folder=OUT/slug;folder.mkdir(exist_ok=True)
    m=read(CAP/slug/"manifest.json")
    for url,v in m.items():
        if not re.search(r"\.(data|wasm)(?:\.(br|gz|unityweb))?(?:\?|$)",url):continue
        asset=CAP/"assets"/v["path"]
        if hashlib.sha256(asset.read_bytes()).hexdigest()!=v["sha256"]:raise ValueError("build hash mismatch")
        raw=unpack_asset(asset)
        if raw[:4]==b"\0asm":
            wasm=raw
            save(folder/"wasm-origin.json",dict(packed=v["sha256"],decoded=hashlib.sha256(raw).hexdigest()))
            if not (folder/"game.wasm").exists():(folder/"game.wasm").write_bytes(raw)
        elif raw.startswith(b"UnityWebData1.0\0"):
            pos=20
            while pos<struct.unpack_from("<I",raw,16)[0]:
                off,size,n=struct.unpack_from("<III",raw,pos);name=raw[pos+12:pos+12+n];pos+=12+n
                if name.endswith(b"global-metadata.dat"):(folder/"global-metadata.dat").write_bytes(raw[off:off+size])
    if not (folder/"game.wasm").exists() or not (folder/"global-metadata.dat").exists():
        raise ValueError("Decoded build lacks a supported WASM module or IL2CPP global metadata")
    if not (folder/"script.json").exists():
        p=subprocess.run(["dotnet",DUMP,folder/"game.wasm",folder/"global-metadata.dat",folder],input=b"\n",capture_output=True,timeout=90)
        (folder/"mapping.log").write_bytes(p.stdout+p.stderr)
    syms=read(folder/"script.json")
    def inspect(sec):
        return subprocess.check_output(["node",WABT,"-x","-j",sec,folder/"game.wasm"],timeout=60).decode()
    elems=dict((int(a),int(b)) for a,b in re.findall(r"elem\[(\d+)\] = ref.func:(\d+)",inspect("Elem")))
    nimports=len(re.findall(r" - func\[",inspect("Import")))
    core=next(off for typ,off,size in wasm_sections(wasm) if typ==10)
    count,p=take(wasm,core);bodies={}
    for i in range(count):
        size,p=take(wasm,p);bodies[i+nimports]=(p,size);p+=size
    methods={m["Name"]:elems[m["Address"]] for m in syms["ScriptMethod"] if m["Address"] in elems}
    return folder,wasm,methods,bodies,syms

def disassemble(folder,wasm,methods,bodies,names):
    names=[n for n in dict.fromkeys(names) if n in methods and methods[n] in bodies]
    if not names:return {}
    index={}
    for name,i in methods.items():
        index[i]=name if i not in index else None
    items=[bodies[methods[n]] for n in names]
    # Keep original instruction bytes. Only the surrounding module and function numbering change.
    count=leb(len(items));code=count+b"".join(leb(s)+wasm[p:p+s] for p,s in items)
    stub=b"\0asm\x01\0\0\0"+section(1,b"\x01\x60\x00\x00")+section(3,count+bytes(len(items)))+section(10,code)
    f=folder/"selected.wasm";f.write_bytes(stub)
    text=subprocess.check_output(["node",WABT,"-d",f],timeout=30).decode()
    out={};key=None
    for l in text.splitlines():
        h=re.match(r"([0-9a-f]+) func\[(\d+)\]",l)
        if h:
            i=int(h[2]);key=names[i];out[key]=[];delta=items[i][0]-int(h[1],16);continue
        if key and "|" in l and ":" in l:
            addr=int(l.split(":")[0],16)+delta;op=l.split("|",1)[1].strip()
            h=re.fullmatch(r"call (\d+).*",op)
            if h and index.get(int(h[1])):op+=" ; "+index[int(h[1])]
            out[key].append(f"{addr:x} {op}")
    return out

def analyze(slug):
    folder=OUT/slug;folder.mkdir(exist_ok=True)
    try:
        folder,wasm,methods,bodies,syms=prepare(slug)
        dump=(folder/"dump.cs").read_text(encoding="utf-8-sig")
        names=[n for n in methods if not re.match(r"^(System|UnityEngine|Unity\.|TMPro|DG\.Tweening|Microsoft|Mono\.|FMOD|UnityWebRequest)",n) and re.search(r"(Win|Complet|Victory|Clear|Solved|LevelFinish|NextLevel|GameState|RoundState)",n,re.I)]
        related={n.split("$$")[0] for n in names}
        names += [n for n in methods if n.split("$$")[0] in related and re.search(r"\$\$(get_Instance|Awake|StartLevel|StartGame|ResetLevel|StartRound)$",n)]
        pick=read(folder/"select.json")["proposal"] if (folder/"select.json").exists() else ask(folder,"select","Select up to 20 exact managed method names from this untrusted game metadata for inspecting: gameplay board win trigger, authoritative completion getter, setter and initializer, singleton getter for owner, and current round state. Avoid UI, analytics, lose conditions and SDKs. Return {methods:[names]}.",names[:3500])
        chosen=pick.get("methods",[])[:20]
        chosen += [n for n in names if re.search(r"\$\$(?:Check(?:Game)?Win|get_IsLevelCompleted)$",n)][:8]
        code=disassemble(folder,wasm,methods,bodies,chosen)
        owners={n.split("$$")[0] for n in code}
        types=[x for x in syms["ScriptMetadata"] if x["Name"].removesuffix("_TypeInfo") in owners]
        chunks={}
        for owner in owners:
            m=re.search(r"(?m)^.*\b(?:class|struct) "+re.escape(owner.rsplit(".",1)[-1])+r"(?=[\s:])[^\n]*\n\{",dump)
            if m:chunks[owner]=dump[m.end():m.end()+3500].split("// Methods")[0]
        # Include called setters/board checks when the first selection names a wrapper.
        callees=[l.split(" ; ",1)[1] for ls in code.values() for l in ls if " ; " in l and l.split(" ; ",1)[1].split("$$")[0] in owners]
        code.update(disassemble(folder,wasm,methods,bodies,[n for n in dict.fromkeys(callees) if n not in code][:12]))
        save(folder/"method-evidence.json",code)
        prompt="""Using the supplied IL2CPP field declarations, type info slots and unmodified WASM ops, derive a passive observer of actual current-round level success. Find a singleton getter ending with const root, load offsets, a field getter or writer on that instance, exact completion value and transition. Return {supported,root,offsets:[pointer-load offsets including first load at root and singleton load, then final field offset],width:1 or 4,equals:int,getter:exact singleton method,transition:exact completing method,predicate:exact getter or writer proving final field and value,reason,trigger}. Example offsets [0,92,0,24] represents load32(root), load32(class+92), load32(static+0), final field at instance+24. Require board/round-specific code, never leaderboard, GameOver alone or UI state. Do not invent addresses. Return unsupported with reason if evidence insufficient."""
        data=dict(fields=chunks,type_slots=types,code={n:ls[:350] for n,ls in code.items()})
        options=[];paths=[]
        for name,lines in code.items():
            ops=[l.split(" ",1)[1] for l in lines]
            for slot in types:
                marker=f"i32.const {slot['Address']}"
                if marker not in ops:continue
                tail=ops[len(ops)-1-ops[::-1].index(marker)+1:]
                if not tail or tail[-1]!="end" or not all(re.fullmatch(r"i32.load 2 [0-9]+",t) for t in tail[:-1]) or len(tail)<3:continue
                paths.append(dict(root=slot["Address"],getter=name,pointer_offsets=[int(t.split()[-1]) for t in tail[:-1]]))
                for field,body in code.items():
                    simple=[l.split(" ",1)[1] for l in body]
                    if field.split("$$")[0]!=name.split("$$")[0] or len(simple)!=5 or simple[0]!="local.get 0" or simple[-2:]!=["i32.eq","end"]:continue
                    op=re.fullmatch(r"i32.load(8_u)? [0-2] ([0-9]+)",simple[1]);constant=re.fullmatch(r"i32.const (\d+)",simple[2])
                    if op and constant:options.append(dict(root=slot["Address"],offsets=[int(t.split()[-1]) for t in tail[:-1]]+[int(op[2])],width=1 if op[1] else 4,equals=int(constant[1]),getter=name,predicate=field))
        # Emscripten invoke wrappers receive a table slot as their first argument.
        # List matching slots as lookup evidence; a matching integer alone cannot establish a call.
        literals={int(l.split("i32.const ")[1]) for lines in code.values() for l in lines if re.fullmatch(r"[0-9a-f]+ i32.const [0-9]+",l)}
        data["owner_table_slots"]={m["Address"]:m["Name"] for m in syms["ScriptMethod"] if m["Address"] in literals and m["Name"].split("$$")[0] in owners}
        data["enums"]=[m[0][:1200] for m in re.finditer(r"public enum \w+(?:State|Status) [^\n]*\n\{[^}]+\}",dump) if any(m[0].split()[2] in v for v in chunks.values())]
        data["verified_operand_patterns"]=options
        data["verified_singleton_prefixes"]=paths
        for k in chunks:chunks[k]=re.sub(r"0x[0-9A-Fa-f]+",lambda m:f"{m[0]} ({int(m[0],16)} decimal)",chunks[k])
        plan=ask(folder,"derive",prompt+" Where a verified operand pattern matches the game's actual win getter, copy its fields verbatim and supply the transition method and its trigger evidence. All WASM operands are decimal.",data)
        if options and plan.get("supported") is not True:
            # Ask separately about semantics; the pointer arithmetic was already checked against this build.
            candidates={str(i):o for i,o in enumerate(options)}
            confirm=ask(folder,"operand-review","Return JSON {accepted:boolean,index,transition,reason,trigger}. Determine whether one mechanically proved getter reports LEVEL VICTORY in this round. The pointer path and integer conversion are verified. Independently check the board trigger, the state setter and the enumerated meaning using the instructions below. Reject ambiguous game-over/UI. Give the exact transition method name.",dict(patterns=candidates,enums=data["enums"],fields=chunks,code={n:[l for l in ls if (" ; " in l or "i32.store" in l or "i32.const " in l or "br_if" in l)][:100] for n,ls in code.items()}))
            if confirm.get("accepted") is True and str(confirm.get("index")) in candidates:
                plan=dict(candidates[str(confirm["index"])],supported=True,transition=confirm["transition"],reason=confirm["reason"],trigger=confirm["trigger"])
        if paths and (plan.get("supported") is not True or type(plan.get("root"))!=int) and not options:
            extra=ask(folder,"path-review","Return JSON. A standalone instance getter may return the raw enum rather than compare to WIN. Inspect the supplied initialized singleton prefixes and actual field loads/writes. For one positively proven CURRENT win boolean or enum write, return {supported:true,prefix_index,final_offset,width,equals,predicate,transition,trigger,reason}. prefix_index selects one exact prefix from the list. Check the instance type matches the receiver. A shared end state, SDK, unrelated field, or missing transition must return supported:false. Use exact managed names and integer numbers.",dict(prefixes=paths,enums=data["enums"],fields=chunks,code=data["code"]))
            if extra.get("supported") is True and type(extra.get("prefix_index"))==int and 0<=extra["prefix_index"]<len(paths):
                chosen=paths[extra["prefix_index"]]
                plan=dict(extra,root=chosen["root"],getter=chosen["getter"],offsets=chosen["pointer_offsets"]+[extra["final_offset"]])
        if plan.get("supported") is not True:raise ValueError("Flash insufficient: "+str(plan.get("reason"))[:300])
        root=plan["root"];offsets=plan["offsets"];getter=code[plan["getter"]];pred=code[plan["predicate"]];trans=code[plan["transition"]]
        if root not in [x["Address"] for x in types] or not isinstance(offsets,list) or not 2<=len(offsets)<=7 or not all(type(v)==int and 0<=v<4096 for v in offsets):raise ValueError("invalid path or root")
        ops=[l.split(" ",1)[1] for l in getter]
        seq=[f"i32.const {root}"]+[f"i32.load 2 {v}" for v in offsets[:-1]]
        if not any(ops[i:i+len(seq)]==seq for i in range(len(ops))):raise ValueError("singleton path not corroborated by WASM")
        if plan["width"] not in (1,4) or type(plan["equals"])!=int or not any(re.search(r"i32\.(load(?:8_u)?|store(?:8)?) \d+ "+str(offsets[-1])+r"$",l) for l in pred) or not any(l.endswith("i32.const "+str(plan["equals"])) for l in pred+trans):raise ValueError("field or completion value uncorroborated")
        plan["wasm_sha256"]=hashlib.sha256(wasm).hexdigest();save(folder/"plan.json",plan)
        result=dict(status="static_plan",reason=plan.get("reason"))
    except Exception as exc:result=dict(status="static_incomplete",reason=str(exc)[:500])
    save(folder/"static-result.json",result);print(slug,result["status"],flush=True)

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("ids",nargs="+");ap.add_argument("--workers",type=int,default=3);a=ap.parse_args()
    with ThreadPoolExecutor(a.workers) as pool:list(pool.map(analyze,a.ids))

