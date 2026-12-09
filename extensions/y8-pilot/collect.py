"""Collect a reproducible first-100 inventory from Y8 details and publisher listings."""
import json
import re
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

here = Path(__file__).resolve().parent
base = "https://www.y8.com"
session = requests.Session()
session.mount("https://", HTTPAdapter(max_retries=Retry(total=2, backoff_factor=1, status_forcelist=[429,502,503,504])))
def page(url):
    response = session.get(url, timeout=12)
    response.raise_for_status()
    return BeautifulSoup(response.content, "html.parser")

def provenance(doc,url):
    items={}
    for item in doc.select(".game-info__item"):
        label=item.select_one(".name")
        value=item.select_one(".data")
        if label and value:items[label.get_text(strip=True).lower().rstrip(":")]=value.get_text(" ",strip=True)
    canonical=doc.select_one('link[rel=canonical],meta[property="og:url"]')
    return dict(author=items.get("developer"),category=items.get("category"),published=items.get("added on"),
                canonical=(canonical.get("href") or canonical.get("content")) if canonical else url,
                detail_checked_utc=datetime.now(timezone.utc).isoformat())

def main():
    seeds = "rubik_s_cube_3d daily_sokoban unblock_cube_3d 3d_sokoban 2048".split()
    sources = {s:"anchor" for s in seeds}
    for number in (1,2,3):
        url = f"{base}/games_for_your_website?page={number}"
        for frame in page(url).select('iframe[src*="/embed/"]'):
            slug = frame['src'].split('/embed/')[-1].split('?')[0]
            if re.fullmatch('[a-z0-9_-]+', slug):
                sources.setdefault(slug,url)
        if len(sources)>=110: break
    output = here/"inventory.jsonl"
    rows = [json.loads(l) for l in output.read_text(encoding="utf8").splitlines()] if output.exists() else []
    entries = {r["entry"] for r in rows if r["entry"]}
    for slug,source in sources.items():
        if len(rows)>=100: break
        if any(r["slug"]==slug for r in rows): continue
        url = f"{base}/games/{slug}"
        try:
            doc = page(url)
            title = doc.select_one("h1").get_text(strip=True)
            el = doc.select_one("#item-direct-container")
            if not el and (outer := doc.select_one("[async_content]")):
                el = BeautifulSoup(outer["async_content"], "html.parser").select_one("#item-direct-container")
            raw=(el.get("data-src") or el.get("src")) if el else None
            entry=urljoin(url,raw) if raw else None
            if entry in entries: continue
            tags = sorted({a.get_text(strip=True) for a in doc.select('a[href*="/tags/"]') if a.get_text(strip=True)})
            item = dict(slug=slug,title=title,url=url,source=source,entry=entry,tags=tags,
                        desc=(doc.select_one(".game-description__answer").get_text(" ",strip=True)[:180] if doc.select_one(".game-description__answer") else ""),
                        controls=[x.get_text(" ",strip=True) for x in doc.select(".game-controls__key-action") if 'Fullscreen' not in x.get_text()])
            item.update(provenance(doc,url))
            with output.open("a",encoding="utf8") as f: f.write(json.dumps(item,ensure_ascii=False)+"\n")
            rows.append(item)
            if entry: entries.add(entry)
            print(len(rows),slug,flush=True)
        except Exception as e: print(slug,type(e).__name__,flush=True)
    if len(rows)!=100: raise RuntimeError(f"Only {len(rows)} unique details")
if __name__=="__main__": main()
