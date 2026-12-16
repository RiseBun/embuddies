#!/usr/bin/env bash
set -euo pipefail
cd /home/li/projects/agentic-robotics

OUT="research/video2sim_desk_demo/scene_mug_plate_triposr"
echo "=== 1. Run Video2Sim v2 (TripoSR Neural 3D + Official CoACD Convex Decomposition) ==="
.venv/bin/python -u scripts/linux/video2sim_reconstruct.py \
  --input research/video2sim_desk_demo/real_desk_sample.jpg \
  --mesh-backend triposr \
  --triposr-res 160 \
  --pose-jitter-xy 0.025 \
  --out "$OUT"

echo "=== 2. Render 4-panel Neural 3D Real-to-Sim Comparison ==="
PYTHONPATH=cap-runtime .venv-libero/bin/python - << 'PY'
from pathlib import Path
from PIL import Image
from agentic_cap.video2sim_env import make_video2sim_adapte

scene_dir = Path("research/video2sim_desk_demo/scene_mug_plate_triposr")
ad = make_video2sim_adapter(scene_dir / "scene_spec.json", camera_height=480, camera_width=640, horizon=20000)
obs1 = ad.reset("video2sim:scene_mug_plate_triposr", seed=1)
Image.fromarray(obs1.cameras["agentview"].rgb).save(scene_dir / "sim_agentview_seed1.png")
ad.close()

p1 = Image.open(scene_dir / "keyframe.png").convert("RGB").resize((480, 360))
p2 = Image.open(scene_dir / "debug_sam3_overlay.png").convert("RGB").resize((480, 360))
p3 = Image.open(scene_dir / "debug_depth.png").convert("RGB").resize((480, 360))
p4 = Image.open(scene_dir / "sim_agentview_seed1.png").convert("RGB").resize((480, 360))
panel = Image.new("RGB", (960, 720))
panel.paste(p1, (0, 0))
panel.paste(p2, (480, 0))
panel.paste(p3, (0, 360))
panel.paste(p4, (480, 360))
panel.save(scene_dir / "debug_reconstruction_panel.png")
print("Saved TripoSR+CoACD 4-panel:", scene_dir / "debug_reconstruction_panel.png")
PY

echo "=== 3. Verify Zero-Shot RUA v3 on TripoSR + CoACD MuJoCo scene (seeds 1-2) ==="
/home/li/.local/share/agentic-robotics/tools/node/bin/node scripts/linux/run-libero-pilot.mjs \
  --mode verified_v3 \
  --v2s-scene "$OUT/scene_spec.json" \
  --seeds 1,2 \
  --record-dataset \
  --cam-res 320x240 \
  --out research/video2sim_desk_demo/triposr_rua_r0
