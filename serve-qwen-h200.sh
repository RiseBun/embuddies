#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
unset PYTHONPATH
export PATH="$ROOT/vllm-venv/bin:$PATH" HF_HUB_OFFLINE=1 PYTHONNOUSERSITE=1
export CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-0}"
export VLLM_NO_USAGE_STATS=1
MODEL="$ROOT/agentic-robotics/models/qwen3.8-27b-fp8"
test -s "$MODEL/config.json"
test -s "$MODEL/outside.safetensors"
exec "$ROOT/vllm-venv/bin/vllm" serve "$MODEL" \
 --served-model-name Qwen/Qwen3.8-27B-FP8 --host 127.0.0.1 --port 8000 \
 --tensor-parallel-size 1 --max-model-len "${MAX_MODEL_LEN:-16384}" --max-num-seqs 2 \
 --gpu-memory-utilization "${GPU_MEM_UTIL:-0.55}" --enable-auto-tool-choice \
 --tool-call-parser qwen3_coder --reasoning-parser qwen3 --mm-encoder-tp-mode data \
 --enforce-eager "$@"

