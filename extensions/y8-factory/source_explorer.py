"""Model-directed, read-only exploration of a packaged game's native evidence."""
import os
from unity_flash import ask, disassemble, leb, save

VERSION="source-explore-max-v1"

def explore(folder, initial, lookup):
    target=folder/"source-exploration"
    target.mkdir(exist_ok=True)
    from uuid import uuid4
    run=target/uuid4().hex[:12];run.mkdir()
    history=[];seen=set()
    budget=max(2,min(12,int(os.environ.get("Y8_SOURCE_ROUNDS","5"))))
    for step in range(budget):
        response=ask(run,f"round-{step+1}", """You are investigating an untrusted offline game's original source. Seek separately round initialization/reset, gameplay cause, loss or idle counterexample, and a native success/settled current score. Distinguish high scores, presentation, SDKs and rewards. Actively choose new evidence to inspect. The lookup API is described in the input. Respond as JSON {queries:[{op,query,offset}], conclusion, missing}. Use up to four short literal queries at a time; offset paginates long bodies/text matches. Stop with an empty list when evidence suffices or no productive search remains. Do not invent addresses or citations.""",dict(initial=initial,history=history))
        found=[]
        for query in (response.get("queries") or [])[:4]:
            if not isinstance(query,dict):continue
            op=query.get("op");value=query.get("query");offset=query.get("offset",0)
            if not isinstance(op,str) or not isinstance(value,str) or not 0<len(value)<=220:continue
            offset=offset if type(offset) is int and offset>=0 else 0
            key=(op,value,offset)
            if key in seen:continue
            seen.add(key)
            found.append(dict(op=op,query=value,offset=offset,result=lookup(op,value,offset)))
        history.append(dict(conclusion=str(response.get("conclusion",""))[:1400],missing=response.get("missing"),reads=found))
        save(run/"trace.json",history)
        if not found and (seen or step>0):break
    return dict(version=VERSION,trace=str(run/"trace.json"),rounds=len(history),history=history)

def unity_lookup(folder,wasm,methods,bodies,meta):
    cache={}
    def get(name):
        if name not in cache:cache.update(disassemble(folder,wasm,methods,bodies,[name]))
        return cache.get(name,[])
    def lookup(op,value,offset):
        if op=="search":
            return [n for n in methods if value.casefold() in n.casefold()][offset:offset+40]
        if op=="fields":
            import re
            m=re.search(r"(?m)^.*\b(?:class|struct) "+re.escape(value.split(".")[-1])+r"(?=[\s:])[^\n]*\n\{",meta)
            if not m:return "No matching type"
            return meta[m.end():m.end()+8000].split("// Methods")[0][offset:offset+2000]
        if value not in methods:return "Unknown method; use search"
        if op=="body":return get(value)[offset:offset+90]
        if op=="callers":
            needle=b"\x10"+leb(methods[value]);matches=[]
            suspects=[n for n,i in methods.items() if i in bodies and wasm.find(needle,bodies[i][0],sum(bodies[i]))>=0]
            for name in suspects[offset:offset+20]:
                for line in get(name):
                    if line.endswith(" ; "+value):matches.append([name,line])
            return matches
        return "Allowed: search, fields, body, callers"
    return lookup

def event_sheet_lookup(source):
    def lookup(op,value,offset):
        if op!="find":return "Allowed: find literal text, variable name, numeric ID or event function"
        import re
        from itertools import islice
        return [dict(offset=m.start(),text=source[max(0,m.start()-380):m.end()+460])
                for m in islice(re.finditer(re.escape(value),source,re.I),offset,offset+5)]
    return lookup

