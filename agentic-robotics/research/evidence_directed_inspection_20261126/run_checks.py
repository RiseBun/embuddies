import subprocess,json,os
from pathlib import Path
p=Path('/home/li/projects/agentic-robotics');out=p/'research/evidence_directed_inspection_20261126'
node=Path('/home/li/.local/share/agentic-robotics/tools/node/bin/node')
env=dict(os.environ,PATH=str(node.parent)+':'+os.environ.get('PATH',''),PYTHONPATH=str(p/'cap-runtime'))
checks={}
for label,cmd in [('python',[str(p/'.venv/bin/python'),'-m','unittest','discover','-s','cap-runtime/tests']),('node',[str(node.parent/'npm'),'test','--prefix','runtime'])]:
 with (out/(label+'.log')).open('w') as log:r=subprocess.run(cmd,cwd=p,env=env,stdout=log,stderr=subprocess.STDOUT)
 checks[label]={'exit_code':r.returncode};(out/'checks.json').write_text(json.dumps(checks,indent=2))
