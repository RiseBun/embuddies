from pathlib import Path
from agentic_cap.scene_factory.batch import execute
import json,subprocess,sys
from concurrent.futures import ThreadPoolExecutor
root=Path("research/rua24_dec13")
out=root/"final"
out.mkdir()
plan=json.loads((root/"plan.json").read_text())
(out/"plan.json").write_text(json.dumps(plan,indent=2))
jobs=[]
for row in plan:
 name="s%02d"%row["index"]
 src=root/("aligned" if row["index"]<5 else "")/name
 r=json.loads((src/"report.json").read_text())
 if "error" in r:
  assert "settling" in r["error"]
  jobs.append(row)
 else:
  (out/name).symlink_to(src.resolve(),target_is_directory=True)
with ThreadPoolExecutor(3) as ex:
 list(ex.map(lambda row:execute(out,row),jobs))
for m in ("dataset","acceptance"):
 subprocess.run([sys.executable,"-u","-m","agentic_cap.scene_factory."+m,str(out)],check=True)
print("FINISHED")
