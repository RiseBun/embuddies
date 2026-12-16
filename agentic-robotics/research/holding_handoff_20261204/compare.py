import copy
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
cap = root / 'cap-runtime'
environment = dict(os.environ, MUJOCO_GL='egl', PYOPENGL_PLATFORM='egl',
                   JAX_PLATFORMS='cpu', CAP_PROJECT_ROOT=str(root),
                   TABLETOP_MULTIVIEW='0', TABLETOP_INSPECTION_POLICY='lateral',
                   TABLETOP_EXPANDED_HELD_VIEWS='0', TABLETOP_EDGE_SUPPORT='0',
                   TABLETOP_REPLANNED_RETREAT='0')
environment.update(PYTHONPATH=str(cap))
os.environ.update(environment)
sys.path.insert(0, str(cap))

from agentic_cap.tabletop_domain import digest
from agentic_cap.tabletop_memory import SkillLibrary
from agentic_cap.tabletop_scene import runtime_contract

state = {'active': None, 'results': []}


def write(path, body):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(body, indent=2) + '\n')
    temporary.replace(path)


def publish(stage):
    state['active'] = stage
    write(out / 'progress.json', state)
    print(stage, flush=True)


def validate(mode, template, config):
    directory = out / (mode + '-' + config['name'])
    directory.mkdir()
    source = out / mode
    env = dict(environment, PYTHONPATH=os.pathsep.join([str(source), str(cap)]))
    current_contract = subprocess.check_output([
        sys.executable, '-c',
        'from agentic_cap.tabletop_scene import runtime_contract; print(runtime_contract())'
    ], cwd=source, env=env, text=True).strip()
    candidate = copy.deepcopy(template)
    candidate.pop('id')
    candidate.update(runtime_contract=current_contract, state='proposed', validation=[])
    candidate['id'] = digest(candidate)
    library = SkillLibrary(directory / 'library')
    identifier = library.save_candidate(candidate)
    with (directory / 'driver.log').open('w') as log:
        run = subprocess.run([sys.executable, '-u', '-m', 'experiments.tabletop_skill_validation',
            '--library', directory / 'library', '--candidate', identifier,
            '--bindings', json.dumps(config['bindings']), '--records', directory / 'validation'],
            cwd=source, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=450)
    report_file = directory / 'validation/independent-validation.json'
    result = dict(mode=mode, candidate=config['name'], id=identifier, contract=current_contract,
                  exit_code=run.returncode)
    if report_file.exists():
        report = json.loads(report_file.read_text())
        for record in report:
            log = directory / 'validation' / record['episode_id'] / 'events.jsonl'
            events = [json.loads(line) for line in log.read_text().splitlines() if line]
            record['handoff'] = [row for row in events if row['kind'] in {
                'handoff_holding_first_check', 'handoff_holding_wait_result'}]
        result['report'] = report
        if mode == 'bounded' and all(row['candidate_completed'] and row['physical_verified']
                and row['public_verified'] and not row['false_completion'] for row in report):
            library.publish(identifier)
            result['published_to_experiment_library'] = True
    else:
        result['driver_tail'] = (directory / 'driver.log').read_text()[-1500:]
    return result


def main():
    with socket.create_connection(('127.0.0.1', 8118), timeout=5):
        pass
    plan = json.loads((out / 'plan.json').read_text())
    state['source_hashes'] = {mode: hashlib.sha256(
        (out / mode / 'agentic_cap/tabletop_actions.py').read_bytes()).hexdigest()
        for mode in ('instant', 'bounded')}
    for config in plan['candidates']:
        original, = (root / config['source']).glob('*.json')
        template = json.loads(original.read_text())
        for mode in ('instant', 'bounded'):
            publish(mode + '-' + config['name'])
            result = validate(mode, template, config)
            state['results'].append(result)
            print(mode, config['name'], result['exit_code'],
                  [(row['seed'], row['physical_verified'], row['public_verified'], row['error'])
                   for row in result.get('report', [])], flush=True)
    # A new pair of seeds confirms successful variants outside the original migration cases.
    for config in plan['candidates']:
        previous = next(r for r in state['results'] if r['mode'] == 'bounded' and r['candidate'] == config['name'])
        if not previous.get('published_to_experiment_library'):
            continue
        publish('held-out-' + config['name'])
        directory = out / ('bounded-' + config['name'])
        source = out / 'heldout'
        env = dict(environment, PYTHONPATH=os.pathsep.join([str(source), str(cap)]))
        with (directory / 'heldout.log').open('w') as log:
            run = subprocess.run([sys.executable, '-u', str(out / 'heldout.py'),
                '--library', directory / 'library', '--candidate', previous['id'],
                '--bindings', json.dumps(config['bindings']), '--records', directory / 'heldout'],
                cwd=source, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=450)
        report_file = directory / 'heldout/independent-validation.json'
        previous['heldout_exit'] = run.returncode
        previous['heldout_report'] = json.loads(report_file.read_text()) if report_file.exists() else []
        print('HELDOUT',config['name'],run.returncode,[(row['seed'],row['physical_verified'],
             row['public_verified'],row['error']) for row in previous['heldout_report']],flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        state['error'] = repr(error)
        raise
    finally:
        publish(None)
        write(out / 'audit.json', state)
