#!/usr/bin/env bash
set -euo pipefail
cd /home/li/projects/agentic-robotics

echo "=== 1. Dual-venv Unit Tests ==="
PYTHONPATH=cap-runtime .venv-libero/bin/python -m unittest cap-runtime/tests/test_libero_backend.py
PYTHONPATH=cap-runtime .venv/bin/python -m unittest cap-runtime/tests/test_libero_backend.py

echo "=== 2. Commit TripoSR+CoACD, Failure-Driven Flywheel, and Dual-System Skill Library locally ==="
git add \
  cap-runtime/agentic_cap/skill_library.py \
  cap-runtime/agentic_cap/libero_backend.py \
  scripts/linux/video2sim_reconstruct.py \
  scripts/linux/run-failure-driven-flywheel.py \
  scripts/linux/run-libero-pilot.mjs \
  scripts/linux/eval-student-policy.py
git commit -m "feat(agent): add self-growing SkillLibrary, Dual-System Fast-Slow runtime orchestration with OOD slow-brain rescue, TripoSR+CoACD, and failure-driven flywheel"
git log -n 3 --oneline

echo "=== 3. List LIBERO-10 (Long-Horizon) & LIBERO-Goal tasks for Battle 2 ==="
.venv-libero/bin/python - << 'PY'
from libero.libero import benchmark
for suite_name in ["libero_10", "libero_goal"]:
    bm = benchmark.get_benchmark_dict()[suite_name]()
    print(f"\n--- {suite_name} ({bm.n_tasks} tasks) ---")
    for i in range(bm.n_tasks):
        t = bm.get_task(i)
        print(f"  {suite_name}:{i} -> {t.language}")
PY
