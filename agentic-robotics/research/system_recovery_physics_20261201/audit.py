"""Score only after the preregistered physical cohort has closed."""
import hashlib
import json
from pathlib import Path

from agentic_cap.tabletop_evaluation import score_episode


out = Path(__file__).resolve().parent
root = out.parent.parent


def read_json(path):
    return json.loads(path.read_text())


def read_lines(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def contexts(rows):
    for row in rows:
        if row.get('kind') != 'model_request':
            continue
        for msg in row.get('body', {}).get('input', []):
            for part in msg.get('content', []):
                if part.get('type') != 'input_text':
                    continue
                try:
                    value = json.loads(part['text'])
                except (TypeError, ValueError):
                    continue
                if isinstance(value, dict) and 'robot_system' in value:
                    yield value


def main():
    protocol = read_json(out / 'protocol.json')
    progress = read_json(out / 'progress.json')
    expected = [(item['id'], arm) for item in protocol['cases'] for arm in item['arms']]
    assert progress['active'] is None and 'error' not in progress, progress.get('error')
    assert [(r['case'], r['arm']) for r in progress['runs']] == expected
    assert all(hashlib.sha256((root / name).read_bytes()).hexdigest() == digest
               for name, digest in protocol['source_sha256'].items())
    validation = read_json(out / 'validation/independent-validation.json')
    assert {r['seed'] for r in validation} == {301, 302}
    for row in validation:
        assert row['closed'] and row['candidate_completed'] and row['physical_verified']
        assert row['public_verified'] and not row['false_completion']
    base = dict(protocol=protocol, validation=validation, runs=[])
    for run in progress['runs']:
        directory = out / f"{run['case']}-{run['arm']}"
        assert run == read_json(directory / 'result.json')
        episode = directory / 'physical' / run['episode_id']
        score = score_episode(episode, run['goal'])
        events = read_lines(episode / 'events.jsonl')
        workbench_log, = (directory / 'workbench').glob('*/workbench.jsonl')
        workbench = read_lines(workbench_log)
        starts = [r for r in events if r.get('kind') == 'recovery_trial_fault_started']
        clears = [r for r in events if r.get('kind') == 'recovery_trial_fault_cleared']
        assert len(starts) <= 1 and len(clears) <= 1
        if starts:
            assert starts[0]['before_motion']
        for event in clears:
            assert event['source']['control_step'] > event['inspection_started_at_control_step']
        observed_ids = [item['id'] for ctx in contexts(workbench)
                        for item in (ctx.get('retrieved_experiences') or [])]
        assert observed_ids == run['delivered_experience_ids']
        if observed_ids:
            assert set(observed_ids) == {protocol['library']['candidate']}
            assert run['arm'] == 'experience'
        verified = (bool(starts) and run['fault_detected'] and run['status'] == 'completed'
                    and run['online'] == 'verified' and score.get('physical_verified', False)
                    and score.get('public_verified', False)
                    and not score.get('false_completion', False))
        token_records = [(r.get('response') or {}).get('usage') or {} for r in workbench
                         if r.get('kind') == 'model_response']
        wall = None
        if run.get('used_at_first_post_fault_decision'):
            wall = round(run['used']['wall_seconds'] -
                         run['used_at_first_post_fault_decision']['wall_seconds'], 2)
        terminal = dict(run, fault_events=starts, fresh_geometry_events=clears, score=score,
                        model_input_experience_ids=observed_ids,
                        model_tokens=sum(x.get('total_tokens', 0) for x in token_records),
                        rate_limit_waits=sum(x.get('kind') == 'model_rate_limit_wait' for x in workbench),
                        post_fault_seconds=wall, autonomous_recovery=verified)
        base['runs'].append(terminal)
    (out / 'audit-summary.json').write_text(json.dumps(base, ensure_ascii=False, indent=2) + '\n')
    for row in base['runs']:
        summary = {k: row[k] for k in ('case', 'arm', 'status', 'autonomous_recovery',
                                      'post_fault_seconds', 'actual_model_calls', 'rate_limit_waits')}
        summary.update(
            physical=row['score'].get('physical_verified'),
            public=row['score'].get('public_verified'),
            false_completion=row['score'].get('false_completion'),
            scored=row['score'].get('status'),
            experience_on_wire=len(row['model_input_experience_ids']),
            fresh_geometry=len(row['fresh_geometry_events']),
        )
        print(json.dumps(summary))


if __name__ == '__main__':
    main()
