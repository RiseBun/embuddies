"""Natural-failure memory pilot with independent feasibility runs and paired evaluation."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

out = Path(__file__).resolve().parent
root = out.parent.parent
cap = root / 'cap-runtime'
sys.path.insert(0, str(cap))

from agentic_cap.core import Manager
from agentic_cap.tabletop_backend import TabletopBackend
from agentic_cap.tabletop_campaign import TASKS
from agentic_cap.tabletop_domain import digest
from agentic_cap.tabletop_evaluation import score_episode
from agentic_cap.tabletop_memory import SkillLibrary, parameterize_trace
from agentic_cap.tabletop_scene import runtime_contract
from experiments.tabletop_skill_validation import validate_candidate, wait

os.environ.update(MUJOCO_GL='egl', PYOPENGL_PLATFORM='egl', JAX_PLATFORMS='cpu',
                  CAP_PROJECT_ROOT=str(root), TABLETOP_MULTIVIEW='0',
                  TABLETOP_INSPECTION_POLICY='lateral', TABLETOP_REPLANNED_RETREAT='0',
                  TABLETOP_EXPANDED_HELD_VIEWS='0', TABLETOP_EDGE_SUPPORT='0')
node = Path.home() / '.local/share/agentic-robotics/tools/node/bin/node'
discovery_out = out.with_name('natural_embodied_data_20261204')
trial_file = out / 'natural-trial.mjs'
fingerprint_names = [trial_file, Path(__file__).resolve(), out / 'pairing-plan.json',
    *[root / 'runtime/robot' / name for name in (
        'coordinator.mjs', 'model.mjs', 'tabletop-model.mjs', 'runtime-client.mjs',
    )]]
fingerprints = {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in fingerprint_names}
plan = json.loads((out / 'pairing-plan.json').read_text())
task = next(row for row in TASKS if row['id'] == plan['target_task'])
state = dict(active=None, discovery=[], feasibility=[], pairs=[], source=None, candidate=None,
             source_sha256=fingerprints)
frozen_model = None
frozen_runtime = None


def read(path):
    return json.loads(path.read_text())


def read_lines(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def write(path, value):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temp.replace(path)


def update(active=None):
    state['active'] = active
    write(out / 'pairing-progress.json', state)
    print(active, flush=True)


def usage_and_cases(log):
    ids = []
    tokens = 0
    for row in log:
        if row.get('kind') == 'model_response':
            tokens += ((row.get('response') or {}).get('usage') or {}).get('total_tokens', 0)
        if row.get('kind') != 'model_request':
            continue
        for turn in row.get('body', {}).get('input', []):
            for part in turn.get('content', []):
                if part.get('type') != 'input_text':
                    continue
                try:
                    context = json.loads(part['text'])
                except (TypeError, ValueError):
                    continue
                if isinstance(context, dict):
                    ids.extend(item['id'] for item in context.get('retrieved_experiences', []))
    return tokens, ids


def summarize(folder):
    global frozen_model, frozen_runtime
    result_file = folder / 'result.json'
    if not result_file.is_file():
        return dict(folder=folder.name, status='runner_failed',
                    driver_tail=(out / (folder.name + '.log')).read_text()[-700:])
    run = read(result_file)
    protocol = read(folder / 'protocol.json')
    frozen_model = frozen_model or protocol['configuration_fingerprint']
    frozen_runtime = frozen_runtime or protocol['runtime_fingerprint']
    assert protocol['configuration_fingerprint'] == frozen_model, 'Model configuration changed'
    assert protocol['runtime_fingerprint'] == frozen_runtime, 'Runtime configuration changed'
    if not run.get('episode'):
        return dict(folder=folder.name, status=run['status'], error='No physical episode')
    episode = folder / 'physical' / run['episode']['id']
    events = read_lines(episode / 'events.jsonl')
    assert not any(event['kind'] in ('fixture_fault_injected', 'recovery_trial_fault_started', 'rgbd_dropout_started')
                   for event in events)
    closed_score = score_episode(episode, protocol['expected_goal'])
    errors = [dict(id=event['id'], kind=event['kind'], api=event.get('name'),
                   error=event.get('error'), category=(event.get('feedback') or {}).get('category'))
              for event in events if event['kind'] in ('api_error', 'verification_error')]
    after = [dict(id=event['id'], skill=event['segment'].get('skill'))
             for event in events if errors and event['id'] > errors[-1]['id'] and
             event['kind'] == 'segment_finished' and
             event['segment'].get('node_verification', {}).get('status') == 'verified']
    log, = (folder / 'workbench').glob('*/workbench.jsonl')
    workbench = read_lines(log)
    tokens, cases = usage_and_cases(workbench)
    return dict(folder=folder.name, condition=protocol['condition'], seed=protocol['seed'],
                task=protocol['task'], model=protocol['model'], status=run['status'],
                online=run['verification']['status'], physical=closed_score,
                autonomous=bool(run['status']=='completed' and closed_score.get('physical_verified') and
                                closed_score.get('public_verified') and
                                closed_score.get('registered_goal_matches_expected') and
                                not closed_score.get('false_completion')),
                natural_failures=errors, verified_later_skills=after, experience_on_wire=cases,
                provider_tokens=tokens, rate_limit_waits=sum(r['kind']=='model_rate_limit_wait' for r in workbench),
                agent_errors=[r.get('error') for r in workbench if r['kind']=='agent_error'],
                used=run['episode']['used'], wall_seconds=run['task_wall_seconds'],
                last_message=run['messages'][-1:])


def prepare_candidate():
    path = root / plan['source_episode_json']
    episode = read(path)
    events = read_lines(path.parent / 'events.jsonl')
    old = parameterize_trace(dict(episode=episode, events=events))
    rating = score_episode(path.parent)
    assert rating['physical_verified'] and rating['public_verified'] and not rating['false_completion']
    assert [step['name'] for step in old['steps']] == ['acquire_object', 'place_in_region']
    assert any('cuRobo returned no planning result' in (error['message'] or '')
               for error in old['failure_evidence'])
    body = copy.deepcopy(old)
    body.pop('id')
    body.update(runtime_contract=runtime_contract(), migration_source=old['id'])
    candidate = dict(body, id=digest(body))
    library = SkillLibrary(out / 'library')
    library.save_candidate(candidate)
    state['source'] = dict(episode=episode['id'], contract=old['runtime_contract'], score=rating,
                           failure_evidence=old['failure_evidence'], steps=old['steps'])
    update('validate-natural-candidate')
    reports = validate_candidate(out / 'library', candidate['id'], plan['validation_bindings'], out / 'validation')
    library.publish(candidate['id'])
    state['candidate'] = dict(id=candidate['id'], validation=reports, fingerprint=library.fingerprint())
    return candidate['id'], library.fingerprint()


def feasible(seed):
    records = out / ('feasibility-' + str(seed))
    manager = Manager(records, lambda episode: TabletopBackend(episode, evaluation=True))
    creation = manager.create('registry-check', scene=task['scene'], seed=seed, goal=task['goal'])
    episode = manager.episodes[creation['id']]
    attempt = dict(seed=seed, skills=[])
    try:
        wait(lambda: episode.status == 'failed' or bool(episode.snapshot), 40)
        for i, skill in enumerate(plan['feasibility_skills']):
            node_id = 'step-' + str(i)
            episode.submit_plan('plan-' + node_id, episode.revision, {'nodes':[dict(id=node_id, skill=skill)]})
            wait(lambda: episode.observe()['system']['task']['nodes'][0]['status'] == 'ready', 20)
            system = episode.observe()['system']
            node_view = system['task']['nodes'][0]
            identifier = episode.execute_skill(node_id, episode.revision,
                                                system['state_id'], node_view['id'], skill)
            wait(lambda: episode.active is None, 100)
            segment = episode.segments[identifier]
            attempt['skills'].append(dict(skill=skill, status=segment['execution'],
                                          effect=(segment.get('node_verification') or {}).get('status'),
                                          error=segment.get('error')))
            if segment['execution'] != 'completed' or segment.get('node_verification', {}).get('status') != 'verified':
                break
        time.sleep(1.5)
        attempt['online'] = episode.finish(episode.revision)['status']
    except Exception as exc:
        attempt['error'] = str(exc)
    finally:
        episode.close()
    attempt['physical'] = score_episode(episode.directory, task['goal'])
    attempt['included'] = bool(attempt.get('online') == 'verified' and
                               attempt['physical'].get('physical_verified') and
                               len(attempt['skills']) == len(plan['feasibility_skills']))
    return attempt


def model_run(seed, condition):
    folder = out / ('region' + str(seed) + '-' + condition)
    args = [node, trial_file, '--output', folder, '--seed', str(seed), '--task', 'region',
            '--condition', condition, '--library', out / 'library']
    with (out / (folder.name + '.log')).open('w') as log:
        process = subprocess.run(args, cwd=root, stdout=log, stderr=subprocess.STDOUT, timeout=720)
    summary = summarize(folder)
    summary['exit_code'] = process.returncode
    return summary


def main():
    update('wait-for-natural-discovery')
    end = time.monotonic() + 2200
    while time.monotonic() < end:
        status = read(discovery_out / 'discovery-progress.json')
        if status['active'] is None:
            break
        time.sleep(5)
    else:
        raise TimeoutError('Natural discovery had not reached a terminal state')
    for row in status['finished']:
        result = summarize(discovery_out / row['name'])
        result['runner'] = row
        state['discovery'].append(result)
    try:
        ident, library_fingerprint = prepare_candidate()
    except ValueError as error:
        state['candidate_rejection'] = str(error)
        audit = out / 'validation/independent-validation.json'
        if audit.is_file():
            state['rejected_validation'] = read(audit)
        ident = library_fingerprint = None
    for seed in plan['feasibility_seeds']:
        update('check-bottom-layer-' + str(seed))
        state['feasibility'].append(feasible(seed))
    if not ident:
        return
    qualified = [row['seed'] for row in state['feasibility'] if row['included']][:plan['maximum_pairs']]
    state['qualified_seeds'] = qualified
    assert SkillLibrary(out / 'library').fingerprint() == library_fingerprint
    for index, seed in enumerate(qualified):
        pair = dict(seed=seed, arms=[])
        state['pairs'].append(pair)
        arms = ['system_no_memory', 'system_with_memory']
        if index % 2:
            arms.reverse()
        for arm in arms:
            update(f'held-out-{seed}-{arm}')
            row = model_run(seed, arm)
            assert arm == 'system_with_memory' or not row.get('experience_on_wire')
            assert set(row.get('experience_on_wire', [])) <= {ident}
            pair['arms'].append(row)
        assert SkillLibrary(out / 'library').fingerprint() == library_fingerprint
    for name, expected in fingerprints.items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == expected
    state['model_fingerprint'] = frozen_model
    state['runtime_fingerprint'] = frozen_runtime


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        state['error'] = repr(exc)
        raise
    finally:
        update()
        write(out / 'pairing-audit.json', state)
