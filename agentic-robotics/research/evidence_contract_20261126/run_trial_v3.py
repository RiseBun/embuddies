import subprocess,json,os
from pathlib import Path
p=Path('/home/li/projects/agentic-robotics');out=p/'research/evidence_contract_20261126'
node='/home/li/.local/share/agentic-robotics/tools/node/bin/node'
with (out/'trial-v3.log').open('w') as log:
 r=subprocess.run([node,'runtime/scripts/tabletop-model-trial.mjs','--output',str(out/'support-201-v3'),'--task','support','--seed','201'],cwd=p,stdout=log,stderr=subprocess.STDOUT)
(out/'trial-v3-exit.json').write_text(json.dumps({'exit_code':r.returncode}))
