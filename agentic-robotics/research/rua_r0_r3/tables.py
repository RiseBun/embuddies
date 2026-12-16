import csv,json
from pathlib import Path
d=Path("research/rua_r0_r3")
dest=Path("docs/rua-20261213")
dest.mkdir(exist_ok=True)
def write(name, content):
 plan = json.loads((Path('research/rua24_dec13/final') if name != 'holdout' else d/'holdout').joinpath("plan.json").read_text())
 fields=["trial","physical","public","both","wall","model_calls","tokens","decisions","repeated","timeouts","busy"]
 with (dest/(name+'.csv')).open('w',newline='') as stream:
  writer=csv.writer(stream,lineterminator='\n')
  writer.writerow(["scene","seed","split","target","destination","spec_sha256",*["old_"+k for k in fields],*["new_"+k for k in fields]])
  for row in content['pairs']:
   a,b=row['reference'],row['candidate']
   item=plan[int(row['scene'][1:])]
   assert a["seed"]==b["seed"]==item["seed"]
   writer.writerow([row['scene'],a["seed"],a["split"],item["graph"]["target"],item["graph"]["destination"],row["sha256"],*[arm[key] for arm in [a,b] for key in fields]])
for name in ['paired','holdout','sync','r1','r2','r3_subset']:
 path=d/(name+'.json')
 if path.is_file():write(name,json.loads(path.read_text()))
