#!/usr/bin/env bash
set -euo pipefail
cd /home/li/projects/agentic-robotics
PYTHONPATH=cap-runtime .venv-libero/bin/python -m unittest cap-runtime/tests/test_libero_backend.py
PYTHONPATH=cap-runtime .venv/bin/python -m unittest cap-runtime/tests/test_libero_backend.py
git add cap-runtime/agentic_cap/video2sim_env.py cap-runtime/agentic_cap/libero_backend.py scripts/linux/video2sim_reconstruct.py scripts/linux/run-libero-pilot.mjs scripts/linux/eval-student-policy.py
git commit -m "feat(video2sim): add P2 real-photo/video to parameterized MuJoCo scene generator and RUA v3 / curation bridge"
git log -n 3 --oneline
