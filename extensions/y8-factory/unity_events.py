"""Find native round-completion events by following actual direct WASM calls."""
import hashlib
import re
import sys
import subprocess
from requests.exceptions import RequestException
from unity_flash import OUT, ask, disassemble, leb, prepare, read, save

def trace(slug):
    folder, wasm, methods, bodies, symbols = prepare(slug)
    selected = read(folder / "select.json")["proposal"].get("methods", []) if (folder/"select.json").exists() else []
    seeds = [n for n in selected if n in methods and re.search("win|victor|success|complet|clear|finish", n, re.I)]
    seeds += [n for n in methods if re.search(r"\$\$(?:(?:On)?(?:Level|Game)(?:Win|Won|Completed?|Clear(?:ed)?|Finish(?:ed)?)|(?:Win|Finish|Complete)(?:Game|Level)|Victory|CheckWin)$",n,re.I)]
    seeds = list(dict.fromkeys(seeds))[:18]
    terminal_dir=folder/"terminal-review"
    prior=terminal_dir/"terminal-select.json"
    if prior.exists():
        suggestions=read(prior)["proposal"].get("methods",[])
        seeds+= [n for n in suggestions if n in methods and n not in seeds][:12]
    from source_explorer import explore,unity_lookup,VERSION
    meta=(folder/"dump.cs").read_text(encoding="utf-8-sig")
    visual=terminal_dir/"observations.json"
    leads=read(visual)["decisions"][-3:] if visual.exists() else []
    search=explore(folder,dict(api="search(method substring), fields(type name), body(exact method), callers(exact callee). Offset counts lines, characters or search matches.",seeds=seeds,visual_leads=leads),unity_lookup(folder,wasm,methods,bodies,meta))
    requested=[]
    for step in search["history"]:
        for item in step["reads"]:
            if item["op"] in ("body","callers") and item["query"] in methods:requested.append(item["query"])
            if item["op"]=="callers" and isinstance(item["result"],list):requested.extend(n for n,line in item["result"])
    seeds=list(dict.fromkeys(seeds+requested))
    classification=terminal_dir/"terminal-source.json"
    if classification.exists() and read(classification)["proposal"].get("kind")=="scored_round":
        # Include score writers and their callers even when terminal-screen retrieval
        # only found the methods that display totals.
        gameplay_owners={name.split("$$")[0] for name in seeds}
        writers=[n for n in methods if n.split("$$")[0] in gameplay_owners
                 and re.search(r"\$\$(?:Correct(?:Answer)?|OnCorrect(?:Answer)?|(?:Add|Increase|Increment|Award)(?:Points?|Score)|ScorePoint)$",n,re.I)]
        seeds=list(dict.fromkeys(seeds+writers[:40]))
    if not seeds:raise ValueError("No gameplay outcome method candidates after metadata and terminal review")
    owners = {n.split("$$")[0] for n in seeds}
    related = [n for n in methods if n.split("$$")[0] in owners and re.search(r"\$\$(Awake|Start|StartGame|StartLevel|ResetLevel|Init|GameOver)$", n)]
    targets = {methods[n]:n for n in seeds}
    pattern = re.compile(b"|".join(re.escape(b"\x10"+leb(i)) for i in targets))
    parents = [n for n,i in methods.items() if i in bodies and pattern.search(wasm,bodies[i][0],sum(bodies[i]))]
    code = disassemble(folder,wasm,methods,bodies,list(dict.fromkeys(seeds+related+parents[:75])))
    direct = {n:[(line.split()[0],line.split(" ; ")[1]) for line in rows if " ; " in line and line.split(" ; ")[1] in seeds] for n,rows in code.items()}
    owners.update(n.split("$$")[0] for n,edges in direct.items() if edges)
    meta = (folder/"dump.cs").read_text(encoding="utf-8-sig")
    fields = {}
    for owner in owners:
        m = re.search(r"(?m)^.*\b(?:class|struct) "+re.escape(owner.split(".")[-1])+r"(?=[\s:])[^\n]*\n\{",meta)
        if m:fields[owner]=meta[m.end():m.end()+2400].split("// Methods")[0]
    edges = {n:v for n,v in direct.items() if v}
    focus = dict.fromkeys([*edges,*seeds,*related])
    data = {n:code[n][:240] for n in focus if n in code}
    # Always show a window around real callsites, including ones outside the head.
    windows = {n:[rows[max(0,i-30):i+6] for i,l in enumerate(rows) if " ; " in l and l.split(" ; ")[1] in seeds] for n,rows in code.items() if n in edges}
    context = dict(exploration=search,fields=fields, direct_calls=edges, code=data, callsite_windows=windows)
    if (terminal_dir/"observations.json").exists():
        context["terminal_visual_leads"]=read(terminal_dir/"observations.json")["decisions"]
    if (terminal_dir/"terminal-source.json").exists():
        context["source_followup"]=read(terminal_dir/"terminal-source.json")["proposal"]
    prompt="Derive a fresh-episode gameplay success event from these untrusted IL2CPP and WASM facts. Do not require any singleton. Select an exact verified direct CALL IN THE BRANCH that completes a current level or unlocks the requested gameplay stage after a proven gameplay condition, and an unconditional per-round initialization method entered before play (or a method that initializes this first round). Cite comparison offsets / field semantics, initialization and why failure cannot call this site. Visual leads guide retrieval only. Never equate an end-of-run score or a loss with native victory. Never accept visual UI, rewards, tutorials, ad completion, getters or metadata initialization as the success event. Return JSON {supported,caller,callee,site:hex without 0x,initialize,condition,reason}. When insufficient return supported:false with reason."
    credit=False
    for attempt in range(3):
        label=("credit-review" if credit else "event-review")+("" if attempt==0 or credit and attempt==1 else "-correction")
        result=ask(folder,label,prompt+" caller, callee and initialize must each be exactly one method key from code with no explanation or offset. Put explanations only in condition or reason.",context)
        if not result.get("supported"):
            if not credit and context.get("source_followup",{}).get("kind")=="scored_round" and attempt<2:
                credit=True
                prompt="""Generate a separate task for earning the first native gameplay credit this episode. Select a direct call reached specifically after successful player performance, whose body increments the current episode's credited score or correct-answer count. Show the guarded caller, exact original call offset, evidence of the increment, and a distinct once-per-episode initializer that executes before any credit and never between credits. Reject UI, best scores, pickups of spending currency, passive time, unguarded code, SDK writes and missing evidence. Return JSON {supported,caller,callee,site,initialize,condition,instruction,reason}. The short player-facing instruction must describe earning one actual gameplay credit, never claim to beat the game."""
                continue
            raise ValueError(result.get("reason","unsupported"))
        caller,callee,init=(result.get(k) for k in ("caller","callee","initialize"))
        site=str(result.get("site","")).lower().removeprefix("0x")
        verified=(isinstance(caller,str) and isinstance(callee,str) and isinstance(init,str)
                  and (site,callee) in edges.get(caller,[]) and init in code and methods[init]!=methods[caller])
        if credit:verified=verified and callee in code and bool(str(result.get("instruction") or "").strip()) and any("i32.add" in line for line in code.get(callee,[])) and any("i32.store" in line for line in code.get(callee,[]))
        if verified:
            pos=int(site,16)
            if wasm.startswith(b"\x10"+leb(methods[callee]),pos):break
        context["validation_feedback"]={"rejected":result,"call_in_table":(site,callee) in edges.get(caller,[]),"initializer_key_found":init in code,"problem":"Copy the exact method key for initialize and use no prose in symbol fields. Copy an exact call PC and callee from direct_calls. Return unsupported if the semantics cannot be proved."}
    else:raise ValueError("No proposal matched the original WASM call and distinct initializer after feedback")
    plan=dict(exploration_version=VERSION,exploration_trace=search["trace"],kind="event",wasm_sha256=hashlib.sha256(wasm).hexdigest(),caller=methods[caller],site=pos,initialize=methods[init],callee=methods[callee],condition=result["condition"])
    if context.get("source_followup",{}).get("kind")=="stage_unlock":plan["objective"]="stage_unlock"
    if credit:plan.update(objective="first_gameplay_credit",instruction=result["instruction"])
    from wasm_guard import comparison_guards
    plan["verified_guards"]=comparison_guards(code[caller],site)
    save(folder/"event-plan.json",plan)
    return plan

def analyze(slug):
    folder=OUT/slug
    try:
        trace(slug)
        result=dict(status="event_plan")
    except (RequestException,OSError,subprocess.SubprocessError) as exc:
        result=dict(status="execution_error",reason=str(exc)[:600])
    except Exception as exc:
        result=dict(status="incomplete",reason=str(exc)[:600])
    save(folder/"event-result.json",result)
    print(slug,result,flush=True)

if __name__=="__main__":
    for name in sys.argv[1:]:analyze(name)

