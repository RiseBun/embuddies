#!/usr/bin/env bash
set -euo pipefail
# Run on Thor. Forward only the local model endpoint while this job runs.
case "${1:-}" in
  --replay|--check)
    exec ssh -T matpool bash /root/agentic-robotics/cap-runtime/run-eua-core.sh "$1" ;;
  *)
    if (( $# )); then
        printf '%s\n' "$*"
    else
        cat
    fi | ssh -T -o ExitOnForwardFailure=yes -R 127.0.0.1:18934:127.0.0.1:8000 matpool bash /root/agentic-robotics/cap-runtime/run-eua-core.sh ;;
esac
