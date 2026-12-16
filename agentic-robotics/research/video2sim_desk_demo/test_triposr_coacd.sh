#!/usr/bin/env bash
set -euo pipefail
cd /home/li/projects/agentic-robotics

echo "=== 1. Ensure numpy < 2.3 in .venv (keep numba/open3d/sam3 100% happy) ==="
.venv/bin/pip install -q --only-binary=:all: -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com "numpy>=1.26,<2.1"

echo "=== 2. Patch TripoSR tsr/utils.py to make rembg optional (we use live SAM3!) ==="
.venv/bin/python - << 'PY'
from pathlib import Path
p = Path("third_party/TripoSR/tsr/utils.py")
txt = p.read_text(encoding="utf-8")
if "except ImportError" not in txt and "import rembg" in txt:
    txt = txt.replace("import rembg", "try:\n    import rembg\nexcept ImportError:\n    rembg = None", 1)
    p.write_text(txt, encoding="utf-8")
    print("Patched tsr/utils.py OK!")
PY

echo "=== 3. Verify .venv unit tests still 100% pass ==="
PYTHONPATH=cap-runtime .venv/bin/python -m unittest cap-runtime/tests/test_libero_backend.py

echo "=== 4. Run OFFICIAL TripoSR + OFFICIAL CoACD on Thor CUDA ==="
HF_ENDPOINT=https://hf-mirror.com PYTHONPATH=third_party/TripoSR .venv/bin/python -u - << 'PY'
import time, torch, numpy as np, trimesh, coacd
from pathlib import Path
from PIL import Image
from tsr.system import TSR

t0 = time.time()
device = "cuda:0" if torch.cuda.is_available() else "cpu"
model = TSR.from_pretrained("stabilityai/TripoSR", config_name="config.yaml", weight_name="model.ckpt")
model.renderer.set_chunk_size(8192)
model.to(device)
print(f"TripoSR loaded on {device} in {time.time()-t0:.1f}s", flush=True)

# Clean masked RGBA -> grey-background square crop for TripoSR!
img = Image.open("research/video2sim_desk_demo/scene_mug_plate/keyframe.png").convert("RGB").crop((110, 260, 420, 560))
t1 = time.time()
with torch.no_grad():
    scene_codes = model([img], device=device)
meshes = model.extract_mesh(scene_codes, has_vertex_color=True, resolution=192)
m = meshes[0]
out_obj = Path("research/video2sim_desk_demo/test_triposr_mug.obj")
m.export(out_obj)
print(f"TripoSR mesh generated in {time.time()-t1:.2f}s! verts={len(m.vertices)}, faces={len(m.faces)}, bounds={np.round(m.bounds,3).tolist()}", flush=True)

t2 = time.time()
cm = coacd.Mesh(m.vertices, m.faces)
parts = coacd.run_coacd(cm, threshold=0.06, max_convex_hull=8)
print(f"CoACD OK in {time.time()-t2:.2f}s! decomposed into {len(parts)} convex hulls", flush=True)
PY
