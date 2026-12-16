from pathlib import Path
import json, subprocess
out = Path(__file__).resolve().parent
root = out.parent.parent
node = Path.home() / '.local/share/agentic-robotics/tools/node/bin/node'
plan = json.loads((out / 'plan.json').read_text())
progress = dict(active=None, finished=[])
def write_state():
    tmp = out / '.progress.tmp'
    tmp.write_text(json.dumps(progress, indent=2))
    tmp.replace(out / 'discovery-progress.json')
for case in plan['discovery']:
    name = case['name']
    progress['active'] = name
    write_state()
    with (out / (name + '.log')).open('w') as log:
        try:
            run = subprocess.run([str(node), str(out / 'natural-trial.mjs'), '--task', case['task'],
                                  '--seed', str(case['seed']), '--output', str(out / name)],
                                 cwd=root, stdout=log, stderr=subprocess.STDOUT, timeout=720)
            progress['finished'].append(dict(case, exit_code=run.returncode))
        except subprocess.TimeoutExpired:
            progress['finished'].append(dict(case, error='runner timeout'))
    progress['active'] = None
    write_state()
