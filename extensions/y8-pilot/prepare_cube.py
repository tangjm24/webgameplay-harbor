"""Pin a one-turn starting scramble. Preserve all original moves and the native win check."""
import gzip
import hashlib
import shutil
from pathlib import Path
here=Path(__file__).resolve().parent
root=here.parents[1]
task=root/"build/y8-cube-one-turn"
for name in ["environment","tests"]: shutil.copytree(root/name,task/name,dirs_exist_ok=True,ignore=shutil.ignore_patterns("__pycache__"))
shutil.copy2(root/"task.toml",task)
(task/"instruction.md").write_text("Start the game, inspect the scrambled cube, and restore its six faces using the GUI. Leave the game on the victory screen.\n")
game=task/"environment/game"
f=game/"Build/RubiksWGL_build.asm.code.unityweb"
blob=f.read_bytes()
assert hashlib.sha256(blob).hexdigest()=="4f1ea3761b9371d7e4fddefd7be41f57ae452f7d623c761c5375e58b490610d1"
t=gzip.decompress(blob).decode()
a=t.index("function cdf(")
b=t.index("function ",a+9)
shuffle=t[a:b]
for old,new in [("i=Vdh(0,0,3,0)|0;switch","c[(c[f>>2]|0)+32>>2]=1;i=0;switch"),("Tah(g,Rcf(g,h,0,i?1:-1,0)|0,0)|0;","Tah(g,Rcf(g,0,0,1,0)|0,0)|0;")]:
    assert shuffle.count(old)==1
    shuffle=shuffle.replace(old,new)
end=blob.index(b"UnityWeb Compressed Content (gzip)\0")+len(b"UnityWeb Compressed Content (gzip)\0")
f.write_bytes(blob[:end]+gzip.compress((t[:a]+shuffle+t[b:]).encode(),compresslevel=1,mtime=0)[10:])
manifest=task/"environment/referee/assets.sha256"
manifest.write_text("".join(f"{hashlib.sha256((game/n).read_bytes()).hexdigest()}  {n}\n" for l in manifest.read_text().splitlines() for n in [l.split("  ",1)[1]]))

