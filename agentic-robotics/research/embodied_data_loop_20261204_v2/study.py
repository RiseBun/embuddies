"""Collect, validate and evaluate two successive additions to the trial library."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

out = Path(__file__).resolve().parent
root = out.parent.parent
cap = root / 'cap-runtime'
sys.path.insert(0, str(cap))

from agentic_cap.tabletop_evaluation import score_episode
from agentic_cap.tabletop_memory import SkillLibrary, parameterize_trace
from agentic_cap.tabletop_scene import runtime_contract

node = Path.home() / '.local/share/agentic-robotics/tools/node/bin/node'
config = dict(TABLETOP_MULTIVIEW='0', TABLETOP_INSPECTION_POLICY='lateral',
              TABLETOP_EXPANDED_HELD_VIEWS='0', TABLETOP_EDGE_SUPPORT='0',
              TABLETOP_REPLANNED_RETREAT='0')
environment = dict(os.environ, **config, PYTHONPATH=str(cap), MUJOCO_GL='egl',
                   PYOPENGL_PLATFORM='egl', JAX_PLATFORMS='cpu', CAP_PROJECT_ROOT=str(root))
os.environ.update(config)
study = json.loads((out / 'study.json').read_text())
state = dict(active=None, rounds={key: {} for key in ('r1', 'r2')})
frozen_model = None


def read(path):
    return json.loads(path.read_text())


def write(path, obj):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
    temp.replace(path)


def publish_status(stage=None):
    state['active'] = stage
    write(out / 'study-progress.json', state)
    print(stage, flush=True)


def goals_match(a, b):
    canon = lambda x: sorted(json.dumps(c, sort_keys=True) for c in x['all'])
    return canon(a) == canon(b)


def model_inputs(logs):
    for row in logs:
        if row.get('kind') != 'model_request':
            continue
        for msg in row.get('body', {}).get('input', []):
            for part in msg.get('content', []):
                if part.get('type') == 'input_text':
                    context = json.loads(part['text'])
                    if isinstance(context, dict) and 'robot_system' in context:
                        yield context


def evaluate_run(folder, row):
    episode_dir = folder / 'physical' / row['episode_id']
    episode = read(episode_dir / 'episode.json')
    assert episode['status'] == 'closed' and episode['active_segment'] is None
    assert goals_match(episode['goal'], row['goal'])
    online = [json.loads(line) for line in (episode_dir / 'events.jsonl').read_text().splitlines() if line]
    starts = [event for event in online if event.get('kind') == 'recovery_trial_fault_started']
    clears = [event for event in online if event.get('kind') == 'recovery_trial_fault_cleared']
    assert len(starts) <= 1 and len(clears) <= 1
    for event in clears:
        assert event['source']['control_step'] > event['inspection_started_at_control_step']
    workbench, = (folder / 'workbench').glob('*/workbench.jsonl')
    log = [json.loads(line) for line in workbench.read_text().splitlines() if line]
    ids = [case['id'] for ctx in model_inputs(log) for case in ctx.get('retrieved_experiences', [])]
    assert ids == row['delivered_experience_ids'], 'Experience counters differ from the actual model request'
    score = score_episode(episode_dir, row['goal'])
    used_after = row.get('used_at_first_post_fault_decision')
    return dict(row, eligible=bool(starts) and row['fault_detected'],
                score=score, fresh_geometry=bool(clears), experience_on_wire=ids,
                timeout_or_limits=[item.get('error', item.get('kind')) for item in log
                                   if item.get('kind') in ('agent_error', 'model_rate_limit_wait')],
                physical_pass=bool(score.get('physical_verified')),
                autonomous_recovery=bool(starts and row['fault_detected'] and
                    row['status'] == 'completed' and row['online'] == 'verified' and
                    score.get('physical_verified') and score.get('public_verified') and
                    not score.get('false_completion')),
                seconds_after_fault=round(row['used']['wall_seconds'] - used_after['wall_seconds'], 2)
                    if used_after is not None else None)


def prepare_batch(name, case, library_path):
    folder = out / name
    folder.mkdir()
    case = dict(case, id='refresh', failedOperation='acquire_object',
                injectedError='Grasp planner input was invalidated before motion')
    write(folder / 'spec.json', dict(cases=[case], library=str(library_path)))
    library = SkillLibrary(library_path)
    write(folder / 'library-frozen.json',
          dict(runtime_contract=runtime_contract(), library_fingerprint=library.fingerprint()))
    return folder


def run_batch(folder):
    with (folder / 'driver.log').open('w') as log:
        subprocess.run([node, out / 'run.mjs', folder], cwd=root, env=environment,
                       stdout=log, stderr=subprocess.STDOUT, timeout=1500, check=True)


def wait_for_first_batch(folder):
    pid = int((folder / 'pid').read_text())
    deadline = time.monotonic() + 1200
    while time.monotonic() < deadline:
        file = Path(f'/proc/{pid}/stat')
        if not file.exists() or file.read_text().split(') ', 1)[1].startswith('Z'):
            return
        time.sleep(3)
    raise TimeoutError('The initial collection exceeded the pilot time limit.')


def score_batch(folder):
    global frozen_model
    progress = read(folder / 'progress.json')
    assert progress['active'] is None and 'error' not in progress, progress
    spec = read(folder / 'spec.json')
    assert [row['arm'] for row in progress['runs']] == spec['cases'][0]['arms']
    protocol = read(folder / 'protocol.json')
    if frozen_model is None:
        frozen_model = protocol['model_fingerprint']
    assert frozen_model == protocol['model_fingerprint'], 'Main model configuration changed'
    for name, expected in protocol['source_sha256'].items():
        actual = hashlib.sha256((root / name).read_bytes()).hexdigest()
        assert actual == expected, f'{name} changed during the study'
    checked = [evaluate_run(folder / f"{row['case']}-{row['arm']}", row) for row in progress['runs']]
    write(folder / 'audit.json', checked)
    return checked


def promote(round_name, collection_dir, library_path):
    good, bad = score_batch(collection_dir)
    state['rounds'][round_name]['collected'] = [good, bad]
    assert [good['arm'], bad['arm']] == ['collect', 'retry']
    assert good['eligible'] and good['autonomous_recovery'] and good['fresh_geometry'], 'No verified recovery to learn'
    assert bad['eligible'] and not bad['autonomous_recovery'], 'The unchanged-retry comparison did not establish a failure'
    source = collection_dir / 'refresh-collect' / 'physical' / good['episode_id']
    trace = dict(episode=read(source / 'episode.json'),
                 events=[json.loads(line) for line in (source / 'events.jsonl').read_text().splitlines() if line])
    candidate = parameterize_trace(trace)
    assert [item['name'] for item in candidate['steps']] == [
        'inspect_object', 'acquire_object', 'place_object' if round_name == 'r1' else 'place_in_region']
    assert candidate['runtime_contract'] == runtime_contract()
    library = SkillLibrary(library_path)
    ident = library.save_candidate(candidate)
    publish_status(round_name + '-validation')
    target = out / (round_name + '-validation')
    with (out / (round_name + '-validation.log')).open('w') as log:
        subprocess.run([sys.executable, '-u', '-m', 'experiments.tabletop_skill_validation',
                        '--library', library_path, '--candidate', ident,
                        '--bindings', json.dumps(study['validation_bindings'][round_name]),
                        '--records', target], cwd=cap, env=environment, stdout=log,
                       stderr=subprocess.STDOUT, timeout=450, check=True)
    validation = read(target / 'independent-validation.json')
    assert {r['seed'] for r in validation} == {301, 302}
    assert all(r['physical_verified'] and r['public_verified'] and r['candidate_completed']
               and not r['false_completion'] for r in validation)
    library.publish(ident)
    state['rounds'][round_name]['candidate'] = dict(id=ident, source=good['episode_id'],
        steps=candidate['steps'], validation=validation, library_fingerprint=library.fingerprint())
    return ident


def main():
    publish_status('r1-collection')
    r1_collection = out / 'r1-collect'
    wait_for_first_batch(r1_collection)
    r1_library = out / 'library-r1'
    r1_id = promote('r1', r1_collection, r1_library)
    publish_status('r1-heldout')
    first = prepare_batch('r1-heldout', study['heldout']['r1'], r1_library)
    run_batch(first)
    first_results = score_batch(first)
    state['rounds']['r1']['heldout'] = first_results

    publish_status('r2-collection')
    r2_collection = prepare_batch('r2-collect', study['collection']['r2'], out / 'library-empty')
    run_batch(r2_collection)
    frozen_previous = SkillLibrary(r1_library).fingerprint()
    r2_library = out / 'library-r2'
    shutil.copytree(r1_library, r2_library)
    r2_id = promote('r2', r2_collection, r2_library)
    assert SkillLibrary(r1_library).fingerprint() == frozen_previous
    publish_status('r2-heldout-expanded-library')
    r2_case = dict(study['heldout']['r2'], arms=['experience'])
    expanded = prepare_batch('r2-heldout-expanded', r2_case, r2_library)
    run_batch(expanded)
    expanded_result, = score_batch(expanded)
    expanded_result['condition'] = 'r1_plus_r2'
    state['rounds']['r2']['heldout'] = [expanded_result]

    publish_status('r2-heldout-previous-library')
    previous = prepare_batch('r2-heldout-previous', r2_case, r1_library)
    run_batch(previous)
    previous_result, = score_batch(previous)
    previous_result['condition'] = 'r1_only'
    state['rounds']['r2']['heldout'].append(previous_result)
    state['model_fingerprint'] = frozen_model
    state['checks'] = dict(r1_candidate_delivered=r1_id in first_results[1]['experience_on_wire'],
                          r2_candidate_delivered=r2_id in expanded_result['experience_on_wire'],
                          r2_candidate_in_prior_control=r2_id in previous_result['experience_on_wire'])


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        state['error'] = repr(exc)
        raise
    finally:
        publish_status()
        write(out / 'study-audit.json', state)
