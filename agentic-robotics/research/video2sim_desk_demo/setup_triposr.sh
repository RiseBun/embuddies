#!/usr/bin/env bash
set -euo pipefail
cd /home/li/projects/agentic-robotics

pkill -f "pip install.*coacd" 2>/dev/null || true
pkill -f "pip install.*scikit-image" 2>/dev/null || true

MIRROR="https://mirrors.aliyun.com/pypi/simple/"

echo "=== 1. Install scikit-image (binary wheel via Aliyun mirror) ==="
.venv/bin/pip install --only-binary=:all: -i "$MIRROR" --trusted-host mirrors.aliyun.com scikit-image

echo "=== 2. Check binary wheel for coacd (instant fallback if none for aarch64) ==="
.venv/bin/pip install --only-binary=:all: -i "$MIRROR" --trusted-host mirrors.aliyun.com coacd || echo "No prebuilt aarch64 coacd wheel -> will use trimesh/open3d multi-convex decomposition"

echo "=== 3. Clone VAST-AI-Research/TripoSR ==="
if [ ! -d third_party/TripoSR/tsr ]; then
  rm -rf third_party/TripoSR
  git clone --depth 1 https://github.com/VAST-AI-Research/TripoSR.git third_party/TripoSR \
    || git clone --depth 1 https://ghfast.top/https://github.com/VAST-AI-Research/TripoSR.git third_party/TripoSR
fi

echo "=== 4. Patch TripoSR isosurface.py for ARM64 skimage marching_cubes ==="
.venv/bin/python - << 'PY'
from pathlib import Path
p = Path("third_party/TripoSR/tsr/models/isosurface.py")
txt = p.read_text(encoding="utf-8")
if "skimage.measure" not in txt:
    old = "from torchmcubes import marching_cubes"
    new = """try:
    from torchmcubes import marching_cubes
except ImportError:
    from skimage.measure import marching_cubes as _sk_mc
    def marching_cubes(vol, level):
        import numpy as _np
        v, f, _, _ = _sk_mc(vol.detach().cpu().numpy(), level=float(level))
        return torch.from_numpy(_np.ascontiguousarray(v, dtype=_np.float32)), torch.from_numpy(_np.ascontiguousarray(f, dtype=_np.int64))"""
    assert old in txt, "marching_cubes import not found"
    p.write_text(txt.replace(old, new, 1), encoding="utf-8")
    print("Patched TripoSR isosurface.py OK!")
else:
    print("TripoSR isosurface.py already patched")
PY

echo "=== 5. Test TripoSR CUDA inference on red_mug crop ==="
HF_ENDPOINT=https://hf-mirror.com PYTHONPATH=third_party/TripoSR .venv/bin/python -u - << 'PY'
import time, torch, numpy as np
from pathlib import Path
from PIL import Image
from tsr.system import TSR

t0 = time.time()
device = "cuda:0" if torch.cuda.is_available() else "cpu"
model = TSR.from_pretrained("stabilityai/TripoSR", config_name="config.yaml", weight_name="model.ckpt")
model.renderer.set_chunk_size(8192)
model.to(device)
print(f"TripoSR loaded on {device} in {time.time()-t0:.1f}s", flush=True)

img = Image.open("research/video2sim_desk_demo/scene_mug_plate/keyframe.png").convert("RGB").crop((110, 260, 420, 560))
t1 = time.time()
with torch.no_grad():
    scene_codes = model([img], device=device)
meshes = model.extract_mesh(scene_codes, has_vertex_color=True, resolution=192)
m = meshes[0]
out_obj = Path("research/video2sim_desk_demo/test_triposr_mug.obj")
m.export(out_obj)
print(f"TripoSR mesh generated in {time.time()-t1:.2f}s! verts={len(m.vertices)}, faces={len(m.faces)}, bounds={np.round(m.bounds,3).tolist()}", flush=True)

try:
    import coacd
    cm = coacd.Mesh(m.vertices, m.faces)
    parts = coacd.run_coacd(cm, threshold=0.06, max_convex_hull=8)
    print(f"CoACD OK! decomposed into {len(parts)} convex hulls", flush=True)
except Exception as e:
    print(f"CoACD unavailable ({type(e).__name__}), using trimesh/open3d multi-convex decomposition", flush=True)
PY
