from pathlib import Path
import subprocess,socket,time,json
p=Path('/home/li/projects/agentic-robotics');out=p/'research/recorded_restore_diagnosis_20261126'
while not (out/'fault202-v2-probe/result.json').exists():time.sleep(5)
while True:
 with socket.socket() as s:
  if s.connect_ex(('127.0.0.1',8121))!=0:break
 time.sleep(2)
with (out/'normal-trial.log').open('w') as log:
 r=subprocess.run(['/home/li/.local/share/agentic-robotics/tools/node/bin/node','runtime/scripts/tabletop-model-trial.mjs','--output',str(out/'normal202'),'--task','support','--seed','202','--inspection','coverage'],cwd=p,stdout=log,stderr=subprocess.STDOUT,timeout=780)
(out/'normal-exit.json').write_text(json.dumps(dict(exit_code=r.returncode)))
