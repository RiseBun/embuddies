#!/usr/bin/env bash
set -euo pipefail
cd /home/li/projects/agentic-robotics
NODE="/home/li/.local/share/agentic-robotics/tools/node/bin/node"
OUT="research/dual_system_benchmark_v2_20261213"
mkdir -p "$OUT"
rm -f research/runtime_failure_inbox.jsonl

echo "=== 1. In-Distribution Strictly Unseen (libero_spatial:2, seeds 9,10,11,12,25,26,27,28): DUAL-SYSTEM AGENT ==="
"$NODE" scripts/linux/run-libero-pilot.mjs \
  --mode dual_system \
  --suite libero_spatial \
  --tasks 2 \
  --seeds 9,10,11,12,25,26,27,28 \
  --skill-library research/skill_library.json \
  --cam-res 320x240 \
  --out "$OUT/id_unseen8_dual"

echo "=== 2. Hard OOD Layout Swap (libero_spatial_swap:2, seeds 1,2,3,4): DUAL-SYSTEM AGENT ==="
"$NODE" scripts/linux/run-libero-pilot.mjs \
  --mode dual_system \
  --suite libero_spatial_swap \
  --tasks 2 \
  --seeds 1,2,3,4 \
  --skill-library research/skill_library.json \
  --cam-res 320x240 \
  --out "$OUT/ood_swap4_dual"

echo "=== 3. Updated Skill Library & OOD Failure Inbox ==="
cat research/skill_library.json
echo "--- runtime_failure_inbox.jsonl ---"
cat research/runtime_failure_inbox.jsonl 2>/dev/null || true
