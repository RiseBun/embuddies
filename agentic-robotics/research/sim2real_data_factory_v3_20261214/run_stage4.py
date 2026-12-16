import json, subprocess, sys
from pathlib import Path

REPO_ROOT = Path("/home/li/projects/agentic-robotics")
OUT = REPO_ROOT / "research/sim2real_data_factory_v3_20261214"

def eval_ckpt(ckpt, specs, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for idx, (sp, seed) in enumerate(specs):
        out_j = out_dir / f"eval_{idx:02d}_s{seed}.json"
        cmd = [
            sys.executable,
            str(REPO_ROOT / "scripts/linux/eval-student-policy.py"),
            "--ckpt", str(ckpt),
            "--suite", "scene_factory",
            "--v2s-scene", str(sp),
            "--seeds", str(seed),
            "--max-steps", "560",
            "--temporal-ensemble",
            "--img-size", "128",
            "--out", str(out_j),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        d = json.loads(out_j.read_text(encoding="utf-8"))
        rows.extend(d["per_seed"])
        r = d["per_seed"][-1]
        print(f"  [{idx+1:02d}/{len(specs)}] seed={seed} ok={r['success']} steps={r['steps']} phase={r['diagnosis_phase']}", flush=True)
    sr = sum(1 for r in rows if r["success"]) / max(1, len(rows))
    phases = {}
    for r in rows:
        p = r.get("diagnosis_phase", "unknown")
        phases[p] = phases.get(p, 0) + 1
    return {
        "n_eval": len(rows),
        "n_success": sum(1 for r in rows if r["success"]),
        "success_rate": round(sr, 4),
        "failure_phases": phases,
        "episodes": rows,
    }

id_specs = [(OUT / f"id_holdout_specs/id_test_{8001+i}.json", 8001 + i) for i in range(8)]
ood_specs = [(OUT / f"ood_holdout_specs/ood_test_{9001+i}.json", 9001 + i) for i in range(12)]
ckpt_a = OUT / "arm_a_naive/act_naive.pt"
ckpt_b = OUT / "arm_b_full_dr/act_full_dr.pt"

print("=== EVAL ARM A (NAIVE) ON 8 ID SCENES ===", flush=True)
a_id = eval_ckpt(ckpt_a, id_specs, OUT / "eval/arm_a_id")
print("=== EVAL ARM B (FULL DR+REC) ON 8 ID SCENES ===", flush=True)
b_id = eval_ckpt(ckpt_b, id_specs, OUT / "eval/arm_b_id")
print("=== EVAL ARM A (NAIVE) ON 12 STRICTLY UNSEEN OOD SCENES ===", flush=True)
a_ood = eval_ckpt(ckpt_a, ood_specs, OUT / "eval/arm_a_ood")
print("=== EVAL ARM B (FULL DR+REC) ON 12 STRICTLY UNSEEN OOD SCENES ===", flush=True)
b_ood = eval_ckpt(ckpt_b, ood_specs, OUT / "eval/arm_b_ood")

report = {
    "ablation": {
        "arm_a_naive": {"id_eval": a_id, "ood_eval": a_ood},
        "arm_b_full_dr_rec": {"id_eval": b_id, "ood_eval": b_ood},
    }
}
(OUT / "ablation_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print("\n================ FINAL ABLATION SUMMARY ================", flush=True)
print(f"  Arm A (Naive No-DR/No-Rec)   | ID SR = {a_id['success_rate']*100:5.1f}% ({a_id['n_success']}/{a_id['n_eval']}) | Strictly Unseen OOD SR = {a_ood['success_rate']*100:5.1f}% ({a_ood['n_success']}/{a_ood['n_eval']})", flush=True)
print(f"  Arm B (5-Axis+Phys DR + Rec) | ID SR = {b_id['success_rate']*100:5.1f}% ({b_id['n_success']}/{b_id['n_eval']}) | Strictly Unseen OOD SR = {b_ood['success_rate']*100:5.1f}% ({b_ood['n_success']}/{b_ood['n_eval']})", flush=True)
print("========================================================", flush=True)
