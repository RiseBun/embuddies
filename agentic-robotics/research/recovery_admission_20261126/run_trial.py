import subprocess,json
from pathlib import Path
p=Path('/home/li/projects/agentic-robotics');out=p/'research/recovery_admission_20261126'
node='/home/li/.local/share/agentic-robotics/tools/node/bin/node'
with (out/'trial.log').open('w') as log:r=subprocess.run([node,'runtime/scripts/tabletop-model-trial.mjs','--output',str(out/'support-202'),'--task','support','--seed','202'],cwd=p,stdout=log,stderr=subprocess.STDOUT)
(out/'trial-exit.json').write_text(json.dumps({'exit_code':r.returncode}))
