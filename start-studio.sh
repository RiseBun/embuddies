#!/bin/bash
set -e
cd "$(dirname "$0")"
source ./activate.sh
export ROBOCASA_PYTHON="$(command -v python)" NO_PROXY=localhost,127.0.0.1 PYTHONHASHSEED=0
mkdir -p ../logs
start_service() {
  local name=$1 url=$2 script=$3 port=$4
  if curl -fsS --max-time 3 "$url" >/dev/null 2>&1; then echo "$name ready"; return; fi
  nohup setsid python -Bu "$script" --host 127.0.0.1 --port "$port" > "../logs/$name.log" 2>&1 </dev/null &
  local pid=$!
  for i in {1..35}; do
    if curl -fsS --max-time 3 "$url" >/dev/null 2>&1; then echo "$name ready $pid"; return; fi
    if ! kill -0 "$pid" 2>/dev/null; then break; fi
    sleep 1
  done
  tail -15 "../logs/$name.log"
  return 1
}
start_service world http://127.0.0.1:8125/health cap-runtime/agentic_cap/eua_v2/robocasa_world_server.py 8125
start_service studio http://127.0.0.1:8090/api/state scripts/linux/eua31_studio_server.py 8090
