import subprocess,json,os
from pathlib import Path
p=Path('/home/li/projects/agentic-robotics');out=p/'research/recovery_admission_20261126'
node='/home/li/.local/share/agentic-robotics/tools/node/bin/node'
env=dict(os.environ,PATH=str(Path(node).parent)+':'+os.environ.get('PATH',''),PYTHONPATH=str(p/'cap-runtime'))
results={}
for label,cmd in [('python',[str(p/'.venv/bin/python'),'-m','unittest','discover','-s','cap-runtime/tests']),('node',[str(Path(node).parent/'npm'),'test','--prefix','runtime'])]:
 with (out/(label+'.log')).open('w') as f:r=subprocess.run(cmd,cwd=p,env=env,stdout=f,stderr=subprocess.STDOUT)
 results[label]={'exit_code':r.returncode};(out/'checks.json').write_text(json.dumps(results,indent=2))
