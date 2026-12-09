"""Mirror the same-origin assets observed while playing the Y8 build."""
import concurrent.futures
import json
import subprocess
from pathlib import Path

here=Path(__file__).resolve().parent
base="https://storage.y8.com/y8-studio/html5/Gani/2048/"
dest=here.parents[1]/"build/y8-2048/environment/game"
def fetch(url):
    filename=url.removeprefix(base) or "index.html"
    path=dest/filename
    path.parent.mkdir(parents=True,exist_ok=True)
    subprocess.run(["curl.exe","-fsSL","--max-time","25","--retry","4","--retry-all-errors",base+filename,"-o",str(path)],check=True)
if __name__=="__main__":
    log=json.loads((here/"evidence/2048/first/log.json").read_text())
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(fetch,sorted({u for status,u in log["responses"] if status==200 and u.startswith(base)})))

