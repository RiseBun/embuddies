#!/usr/bin/env bash
set -euo pipefail
cd /home/li/projects/agentic-robotics

SCENE="research/video2sim_desk_demo/scene_mug_plate/scene_spec.json"
WORK="research/video2sim_desk_demo/flywheel_mug_plate"
mkdir -p "$WORK"

echo "=== 1. Collect 8 more randomized Zero-Shot RUA v3 demos (seeds 3-10) on Video2Sim scene ==="
/home/li/.local/share/agentic-robotics/tools/node/bin/node scripts/linux/run-libero-pilot.mjs \
  --mode verified_v3 \
  --v2s-scene "$SCENE" \
  --seed-range 3-10 \
  --record-dataset \
  --cam-res 320x240 \
  --out "$WORK/r_collect_3_10"

echo "=== 2. Build Curated HDF5 dataset (combining seeds 1-2 + 3-10 with non-privileged P1 curation policy) ==="
.venv-libero/bin/python -u scripts/linux/build-curation-dataset.py \
  --runs research/video2sim_desk_demo/rua_smoke_r0/arm_verified_v3 "$WORK/r_collect_3_10/arm_verified_v3" \
  --policy research/curation_p0_t2/curation_policy_r3.json \
  --out "$WORK/curated_v2s_mug_plate.h5"

echo "=== 3. Train 20Hz ACT Student Policy on Video2Sim curated data (100 epochs) ==="
.venv-libero/bin/python -u scripts/linux/train-student-policy.py \
  --dataset "$WORK/curated_v2s_mug_plate.h5" \
  --out "$WORK/act_v2s_mug_plate.pt" \
  --arch act \
  --epochs 100 \
  --batch-size 64 \
  --lr 0.0003

echo "=== 4. Evaluate ACT Student on 6 STRICTLY UNSEEN randomized poses (seeds 11-16, with & without TE) ==="
.venv-libero/bin/python -u scripts/linux/eval-student-policy.py \
  --ckpt "$WORK/act_v2s_mug_plate.pt" \
  --v2s-scene "$SCENE" \
  --seeds 11,12,13,14,15,16 \
  --max-steps 420 \
  --exec-horizon 8 \
  --out "$WORK/eval_v2s_unseen6.json"

.venv-libero/bin/python -u scripts/linux/eval-student-policy.py \
  --ckpt "$WORK/act_v2s_mug_plate.pt" \
  --v2s-scene "$SCENE" \
  --seeds 11,12,13,14,15,16 \
  --max-steps 420 \
  --temporal-ensemble \
  --ensemble-k 0.05 \
  --out "$WORK/eval_v2s_unseen6_te.json"

echo "=== VIDEO2SIM FULL FLYWHEEL COMPLETE ==="
