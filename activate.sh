ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="$ROOT/py310:$ROOT/robocasa-ws/robosuite:$ROOT/robocasa-ws/robocasa:$ROOT/lewam-ws/lewam:$ROOT/agentic-robotics/cap-runtime:$ROOT/agentic-robotics/third_party/aspire/src:$ROOT/agentic-robotics/third_party/cap-x:${PYTHONPATH:-}"
export MUJOCO_GL=egl PYOPENGL_PLATFORM=egl
export STABLEWM_HOME="$ROOT/lewam-ws/storage"
cd "$ROOT/agentic-robotics"
