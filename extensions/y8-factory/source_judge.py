"""Find candidate reward signals in shipped code. The model returns evidence and data, never executable code."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import quote, unquote, urljoin, urlsplit

SIGNAL = re.compile(r'(?i)\b(?:score|points|level|won|solved|victory|win|gameover|game_over|completed)\b|(?:add|update|set|increment)(?:score|points|level)|getEventVariableByName|\.registry\.(?:get|set|inc)\b')
IDENT = re.compile(r"[A-Za-z_$][\w$]{0,79}\Z",re.ASCII)
BAD_KEYS={"constructor","__proto__","prototype","document","localStorage","sessionStorage","location","navigator"}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def fetch(url,*,effective=False):
    url=quote(url,safe=":/?&=%+#@,;!$'()*")
    args=["curl","-fsSL","--max-time","25","--max-filesize","18000000"]
    if effective:args.extend(["--write-out","\n%{url_effective}"])
    try:
        raw=subprocess.run([*args,"--noproxy","*",url],capture_output=True,check=True).stdout
    except subprocess.CalledProcessError as error:
        if error.returncode in (22,63):raise
        raw=subprocess.run([*args,"--retry","1",url],capture_output=True,check=True).stdout
    if effective:
        body,actual=raw.rsplit(b"\n",1)
        return body,actual.decode("utf8")
    return raw

def sources(entry):
    from bs4 import BeautifulSoup
    raw,entry=fetch(entry,effective=True)
    base=urljoin(entry,"./")
    doc=BeautifulSoup(raw,"html.parser")
    files={"index.html":raw}
    missing=[]
    refs=re.compile(r"""["']((?:\.{0,2}/)?[\w./-]+\.(?:m?js|json|ts|cs))(?:\?[^"']*)?["']""",re.I)
    urls=[urljoin(entry,s["src"]) for s in doc.select("script[src]")]
    urls.extend(urljoin(entry,ref) for ref in refs.findall(raw.decode("utf8","replace")))
    if any("c2runtime" in u.lower() for u in urls):urls.insert(0,urljoin(base,"data.js"))
    if any(urlsplit(u).path.endswith("/scripts/supportcheck.js") for u in urls):
        urls.insert(0,urljoin(base,"data.json"))
    visited=set()
    while urls and len(visited)<24 and sum(map(len,files.values()))<18000000:
        u=urls.pop(0)
        if u in visited:continue
        if not u.startswith(base):continue
        visited.add(u)
        name=unquote(urlsplit(u).path[len(urlsplit(base).path):])
        if not name or ".." in Path(name).parts or name in files:continue
        try:
            files[name]=fetch(u)
            if name.endswith((".js",".mjs")):
                urls.extend(urljoin(u,ref) for ref in refs.findall(files[name].decode("utf8","replace")))
        except subprocess.CalledProcessError:missing.append(name)
    return files,missing,entry

def snippets(files):
    blocks=[]
    for name,raw in sorted(files.items(),key=lambda pair:(pair[0]=="index.html",len(pair[1]))):
        if not name.endswith((".js",".html",".mjs",".cs",".ts",".json")):continue
        if re.search(r"jquery|analytics|prevent-keys|offlineClient",name,re.I):continue
        source=raw.decode("utf-8-sig","replace")
        hits=[m.start() for m in SIGNAL.finditer(source)]
        # Spread a bounded text budget across large minified files, including late event sheets.
        if len(hits)>48:hits=[hits[i*(len(hits)-1)//47] for i in range(48)]
        intervals=[(0,min(400,len(source)))]
        for pos in hits:
            a,b=max(0,pos-160),min(len(source),pos+200)
            if a<=intervals[-1][1]:intervals[-1]=(intervals[-1][0],max(b,intervals[-1][1]))
            else:intervals.append((a,b))
        blocks.append(dict(file=name,snippets=[dict(offset=a,code=source[a:b]) for a,b in intervals]))
    return blocks

def render(binding):
    variable=json.dumps(binding["variable"])
    if binding["reader"]=="construct3_event":
        return f"() => self.__readConstruct3Round?.({variable}) ?? null"
    if binding["reader"]=="window_path":
        access="window"+"".join("?.["+json.dumps(k)+"]" for k in binding["path"])
        return f'() => {{ const score={access};return Number.isSafeInteger(score)&&score>=0?{{engine:"global",scene:"game",score}}:null; }}'
    template=Path(__file__).with_name("native.js").read_text()
    # Only the specific runtime and exact source-derived field are enabled.
    template=template.replace('getEventVariableByName("score",null)',f'getEventVariableByName({variable},null)').replace('registry.get("score")',f'registry.get({variable})')
    if binding["reader"]=="construct2_event":template=template.replace("const games = window.Phaser?.GAMES;","const games = null;")
    else:template=template.replace("const runtime = window.cr_getC2Runtime?.();","const runtime = null;")
    return template

def verify_assets(report,assets):
    for item in report["citations"]:
        name=item["file"];file=assets/name
        if not file.is_file() or sha(file.read_bytes())!=report["files"][name]:raise ValueError(f"Source/captured build mismatch: {name}")

