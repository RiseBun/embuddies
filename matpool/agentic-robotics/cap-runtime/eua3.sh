#!/usr/bin/env bash
set -eu
cd /root/agentic-robotics
set +x
set -a
source /root/eua-blender/.env
set +a
export PYTHONPATH="$PWD/cap-runtime:$PWD/third_party/aspire/src"
export MUJOCO_GL=egl PYOPENGL_PLATFORM=egl EUA_BLENDER_LOCAL=1
export LD_LIBRARY_PATH="$PWD/.render/gpu/usr/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH:-}"
export __EGL_VENDOR_LIBRARY_FILENAMES="$PWD/.render/gpu/usr/share/glvnd/egl_vendor.d/10_nvidia.json"
exec .venv-eua/bin/python -u -m agentic_cap.eua_v3
