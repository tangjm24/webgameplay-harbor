"""Assemble the Y8 2048 task using the project's GUI runtime and Harbor template."""
import hashlib
import shutil
from pathlib import Path
from local_2048 import native,rng,root,here

task=root/"build/y8-2048"
env=task/"environment"
ref=env/"referee"
ref.mkdir(parents=True,exist_ok=True)
(task/"tests").mkdir(exist_ok=True)
for name in ["Dockerfile","gui_client.py"]:
    shutil.copy2(root/"environment"/name,env/name)
for name in ["start.sh","gui.py"]:
    shutil.copy2(root/"environment/referee"/name,ref/name)
session=(root/"environment/referee/session.py").read_text()
if session.count("        fixture =")!=1: raise ValueError("Unexpected browser bootstrap")
session=session.replace('        fixture =',f'        await page.add_init_script({rng!r})\n        fixture =')
(ref/"session.py").write_text(session,encoding="utf8")
(ref/"native.js").write_text(native)
assets=env/"game"
manifest="".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(assets).as_posix()}\n" for p in sorted(assets.rglob("*")) if p.is_file())
if manifest!=(here/"2048.sha256").read_text():raise ValueError("2048 assets differ from the verified build")
(ref/"assets.sha256").write_text(manifest)
shutil.copy2(root/"tests/test.sh",task/"tests")
shutil.copy2(here/"grade.py",task/"tests")
shutil.copy2(root/"task.toml",task)
(task/"instruction.md").write_text("In Y8 2048, play as a guest in Classic mode. Use the arrow keys to merge tiles and reach a current score of at least 8. Leave the game on that board. Use only the supplied GUI tools.\n")

