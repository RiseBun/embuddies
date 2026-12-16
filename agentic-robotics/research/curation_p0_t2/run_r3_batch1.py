#!/usr/bin/env python3
"""Round 3 Scaling & Curation Benchmark on 12 strictly unseen held-out seeds (9-12, 25-32)."""
import json
import subprocess
import sys
from pathlib import Path

PY = sys.executable
ROOT = Path('/home/li/projects/agentic-robotics')
SCRIPTS = ROOT / 'scripts' / 'linux'
WORK = ROOT / 'research' / 'curation_p0_t2'
RUNS = [
    str(WORK / 'r0_raw' / 'arm_verified_v3'),
    str(WORK / 'r3_raw' / 'arm_verified_v3'),
]
UNSEEN_SEEDS = '9,10,11,12,25,26,27,28,29,30,31,32'


def run(cmd, label):
    print(f"\n================ {label} ================", flush=True)
    p = subprocess.run(cmd, check=False)
    if p.returncode != 0:
        raise RuntimeError(f"{label} failed with exit code {p.returncode}")


def main():
    # 1. Build Raw 20-demo dataset (no curation)
    raw_h5 = WORK / 'curated_r3_raw.h5'
    run([PY, str(SCRIPTS / 'build-curation-dataset.py'), '--runs', *RUNS, '--out', str(raw_h5)], 'Build R3 Raw (20 pool, uncurated)')

    # 2. Build Agentic Curated 20-pool dataset using Curator Agent's winning R2 policy (removing explicit exclude_seeds so max_grip_flips/max_length_ratio filter generally!)
    r2_pol = json.loads((WORK / 'curation_policy_r2.json').read_text(encoding='utf-8'))
    r3_pol = dict(r2_pol)
    r3_pol['exclude_seeds'] = []  # Let general non-privileged rules (max_grip_flips=2, max_length_ratio=1.25) filter ANY retry demo across all 20!
    r3_pol_path = WORK / 'curation_policy_r3.json'
    r3_pol_path.write_text(json.dumps(r3_pol, indent=2), encoding='utf-8')
    cur_h5 = WORK / 'curated_r3_cur.h5'
    run([PY, str(SCRIPTS / 'build-curation-dataset.py'), '--runs', *RUNS, '--policy', str(r3_pol_path), '--out', str(cur_h5)], 'Build R3 Curated (generalized R2 policy)')

    raw_man = json.loads(raw_h5.with_suffix('.manifest.json').read_text(encoding='utf-8'))
    cur_man = json.loads(cur_h5.with_suffix('.manifest.json').read_text(encoding='utf-8'))
    print(f"R3 Raw: {raw_man['num_demos']} demos, {raw_man['total_steps']} steps (avg {raw_man['avg_steps_per_demo']})")
    print(f"R3 Cur: {cur_man['num_demos']}/{cur_man['raw_pool_count']} demos (rejected={cur_man['rejected_count']}), {cur_man['total_steps']} steps (avg {cur_man['avg_steps_per_demo']})")
    for r in cur_man.get('rejected_demos', []):
        print(f"   Rejected seed={r['seed']} raw_steps={r['raw_steps']} grip_flips={r['grip_flip_count']} reason={r['reject_reason']}")

    # 3. Train ACT on Raw 20 (80 epochs) & ACT on Curated ~18-19 (100 epochs, matching optimizer steps)
    act_raw_pt = WORK / 'act_r3_raw.pt'
    run([PY, str(SCRIPTS / 'train-student-policy.py'), '--dataset', str(raw_h5), '--out', str(act_raw_pt), '--arch', 'act', '--epochs', '80', '--batch-size', '64', '--lr', '0.0003'], 'Train ACT R3-Raw (80ep)')

    act_cur_pt = WORK / 'act_r3_cur.pt'
    run([PY, str(SCRIPTS / 'train-student-policy.py'), '--dataset', str(cur_h5), '--out', str(act_cur_pt), '--arch', 'act', '--epochs', '100', '--batch-size', '64', '--lr', '0.0003'], 'Train ACT R3-Curated (100ep)')

    # 4. Evaluate ALL checkpoints on the EXACT SAME 12 strictly unseen held-out seeds (9-12, 25-32)
    eval_jobs = [
        ('r0_unseen12', WORK / 'act_r0.pt', False),
        ('r2_unseen12_te', WORK / 'act_r2.pt', True),
        ('r3_raw_unseen12', act_raw_pt, False),
        ('r3_raw_unseen12_te', act_raw_pt, True),
        ('r3_cur_unseen12', act_cur_pt, False),
        ('r3_cur_unseen12_te', act_cur_pt, True),
    ]
    summary = {}
    for tag, ckpt, use_te in eval_jobs:
        out_json = WORK / f'eval_{tag}.json'
        cmd = [
            PY, str(SCRIPTS / 'eval-student-policy.py'),
            '--ckpt', str(ckpt),
            '--suite', 'libero_spatial',
            '--task-id', '2',
            '--seeds', UNSEEN_SEEDS,
            '--max-steps', '420',
            '--exec-horizon', '8',
            '--out', str(out_json),
        ]
        if use_te:
            cmd.extend(['--temporal-ensemble', '--ensemble-k', '0.05'])
        run(cmd, f'Eval {tag} on 12 unseen seeds')
        d = json.loads(out_json.read_text(encoding='utf-8'))
        summary[tag] = {
            'demos': d['num_training_demos'],
            'sr': d['success_rate'],
            'count': f"{d['success_count']}/{d['episodes']}",
            'avg_wall_sec': d['avg_wall_sec'],
            'avg_stalled_steps': d['avg_stalled_steps'],
            'taxonomy': d['failure_taxonomy'],
        }

    (WORK / 'r3_batch1_summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print("\n================ R3 BATCH 1 UNSEEN-12 SUMMARY ================")
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
