"""Frozen matched-scene comparisons with closed physical scoring and exposure audit."""
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

out = Path(__file__).resolve().parent
root = out.parent.parent
isolated = root / 'research/holding_handoff_20261204/bounded'
cap = root / 'cap-runtime'
sys.path[:0] = [str(isolated), str(cap)]
from agentic_cap.tabletop_evaluation import score_episode
from agentic_cap.tabletop_memory import SkillLibrary
from agentic_cap.tabletop_scene import runtime_contract

node = Path.home() / '.local/share/agentic-robotics/tools/node/bin/node'
plan = json.loads((out / 'plan.json').read_text())
library = SkillLibrary(out / 'library')
env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(isolated), str(cap)]),
           CAP_PROJECT_ROOT=str(root), MUJOCO_GL='egl', PYOPENGL_PLATFORM='egl',
           JAX_PLATFORMS='cpu', TABLETOP_MULTIVIEW='0', TABLETOP_INSPECTION_POLICY='lateral',
           TABLETOP_REPLANNED_RETREAT='0', TABLETOP_EXPANDED_HELD_VIEWS='0', TABLETOP_EDGE_SUPPORT='0',
           PAIRED_RUNTIME=str(isolated))
os.environ.update({k:v for k,v in env.items() if k.startswith('TABLETOP_')})
progress = dict(active=None, runs=[], errors=[], library_fingerprint=library.fingerprint(),
                runtime_contract=runtime_contract())
sha_paths = [*sorted((isolated / 'agentic_cap').glob('*.py')),
             *sorted((out / 'library').glob('*.json')),
             out / 'run.py', out / 'paired-trial.mjs', out / 'physics_service.py', out / 'plan.json']
def fingerprints():
    return {str(f.relative_to(root)): hashlib.sha256(f.read_bytes()).hexdigest() for f in sha_paths}
progress['source_sha256'] = fingerprints()
model_fingerprint = None
runtime_fingerprint = None


def read(path):
    return json.loads(path.read_text())


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def persist(stage):
    progress['active'] = stage
    temporary = out / '.progress.tmp'
    temporary.write_text(json.dumps(progress, indent=2) + '\n')
    temporary.replace(out / 'progress.json')


def preference(context):
    return sorted(item['id'] for item in context.get('retrieved_experiences', ()))


def requests(workbench):
    for row in workbench:
        if row.get('kind') != 'model_request':
            continue
        for message in row.get('body', {}).get('input', []):
            for item in message.get('content', []):
                if item.get('type') != 'input_text':
                    continue
                try:
                    context = json.loads(item['text'])
                except (TypeError, ValueError):
                    continue
                if isinstance(context, dict) and context.get('robot_system'):
                    yield context


def inspect(case, arm, folder):
    global model_fingerprint, runtime_fingerprint
    result = read(folder / 'result.json')
    proto = read(folder / 'protocol.json')
    model_fingerprint = model_fingerprint or proto['configuration_fingerprint']
    runtime_fingerprint = runtime_fingerprint or proto['runtime_fingerprint']
    assert model_fingerprint == proto['configuration_fingerprint']
    assert runtime_fingerprint == proto['runtime_fingerprint']
    assert library.fingerprint() == proto['library_fingerprint']
    episode = folder / 'physical' / result['episode']['id']
    assert read(episode / 'episode.json')['status'] == 'closed'
    assert read(episode / 'episode.json')['system']['description']['runtime_contract'] == progress['runtime_contract']
    score = score_episode(episode, proto['expected_goal'])
    events = lines(episode / 'events.jsonl')
    workbench, = (folder / 'workbench').glob('*/workbench.jsonl')
    wb = lines(workbench)
    inputs = list(requests(wb))
    exposed = [preference(context) for context in inputs if preference(context)]
    all_ids = {r['id'] for r in plan['library']}
    assert all(set(row) <= all_ids for row in exposed)
    assert arm == 'system_with_memory' or not exposed
    eligible_inputs = sum(
        context['robot_system'].get('world', {}).get('fresh', False) and
        context['robot_system'].get('task', {}).get('execution', {}).get('last_feedback_category') == 'api_exception'
        for context in inputs
    )
    injected = [e for e in events if e['kind'] == 'recovery_trial_fault_started']
    refreshed = [e for e in events if e['kind'] == 'recovery_trial_fault_cleared']
    assert len(injected) <= 1 and len(refreshed) <= 1
    assert case['mode'] == 'refresh' or not injected
    for row in refreshed:
        assert row['source']['control_step'] > row['inspection_started_at_control_step']
    return dict(mode=case['mode'], seed=case['seed'], arm=arm, status=result['status'],
                score=score, autonomous=bool(result['status']=='completed' and score.get('physical_verified') and
                    score.get('public_verified') and score.get('registered_goal_matches_expected') and
                    not score.get('false_completion')), experience_requests=exposed,
                eligible_inputs=eligible_inputs, controlled_fault_triggered=bool(injected),
                fault_cleared=bool(refreshed),
                errors=[dict(id=e['id'],api=e.get('name'),error=e.get('error'),category=(e.get('feedback') or {}).get('category'))
                        for e in events if e['kind'] in ('api_error','verification_error')],
                actions=[dict(id=e['id'],skill=e['segment'].get('skill'),execution=e['segment'].get('execution'))
                         for e in events if e['kind']=='segment_finished'],
                elapsed_seconds=result['task_wall_seconds'], used=result['episode']['used'],
                waits=sum(r['kind']=='model_rate_limit_wait' for r in wb),
                service_errors=[r.get('error') for r in wb if r['kind']=='agent_error'],
                tokens=sum(((row.get('response') or {}).get('usage') or {}).get('total_tokens', 0)
                           for row in wb if row['kind']=='model_response'),
                last_message=result['messages'][-1:])


def run(case, arm):
    stem = f"{case['mode']}-{case['seed']}-{arm}"
    folder = out / stem
    command = [node, out / 'paired-trial.mjs', '--task', 'region', '--seed', str(case['seed']),
               '--output', folder, '--condition', arm, '--library', out / 'library']
    process_env = dict(env, PAIRED_FAULT=case['mode'])
    with (out / (stem + '.log')).open('w') as log:
        process = subprocess.run(command, cwd=root, env=process_env, stdout=log, stderr=subprocess.STDOUT,
                                 timeout=735)
    if process.returncode:
        raise RuntimeError((out / (stem + '.log')).read_text()[-1100:])
    return inspect(case, arm, folder)


def main():
    assert len(library._files()) == len(plan['library']) == 2
    with socket.create_connection(('127.0.0.1', 8118),timeout=5):
        pass
    for case in plan['cases']:
        for arm in case['arms']:
            assert fingerprints() == progress['source_sha256']
            persist(dict(mode=case['mode'], seed=case['seed'], arm=arm,
                         started_at=time.time()))
            try:
                row = run(case, arm)
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                row = dict(mode=case['mode'], seed=case['seed'], arm=arm,
                           runner_error=str(error), status='runner_failed')
                progress['errors'].append(row)
            progress['runs'].append(row)
            print(json.dumps({k: row.get(k) for k in ('mode','seed','arm','status','autonomous',
                'experience_requests','eligible_inputs','waits','service_errors','runner_error')}),flush=True)
    assert fingerprints() == progress['source_sha256']


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        progress['fatal_error'] = repr(error)
        raise
    finally:
        progress.update(model_fingerprint=model_fingerprint,runtime_fingerprint=runtime_fingerprint)
        persist(None)
        (out / 'audit.json').write_text(json.dumps(progress,indent=2)+'\n')
