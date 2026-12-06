#!/bin/sh
# The full grid: every model in MODELS through every condition in CONDITIONS, n rollouts each.
#
#   EVLAB_KEY=... BASE_URL=https://.../compatible-mode/v1 sh run_grid.sh [n] [concurrency]
#
# One JSONL file per (model, condition) under results/llm, one log under results/llm_logs.
# Files are appended to, so an interrupted grid resumes where it stopped; delete the files
# to start over. To run models in parallel, start one copy per model with MODELS=... .
set -u
N=${1:-30}
CONC=${2:-10}
MODELS=${MODELS:-"deepseek-v4-pro-0813 kimi-k3.1-pro glm-5.3-prime qwen3.8-max-0902"}
CONDITIONS="normal tool_only pressure_only motivated"
: "${EVLAB_KEY:?set EVLAB_KEY}"
: "${BASE_URL:?set BASE_URL}"

mkdir -p results/llm results/llm_logs
for model in $MODELS; do
  for condition in $CONDITIONS; do
    name="${model}_${condition}"
    if [ -f "results/llm/.done_${name}" ]; then
      echo "skip $name (done)"
      continue
    fi
    echo "=== $name  $(date '+%H:%M:%S')"
    python3 -B run_llm.py --base-url "$BASE_URL" --api-key-env EVLAB_KEY --model "$model" \
      --condition "$condition" --n "$N" --concurrency "$CONC" --out "results/llm/${name}.jsonl" \
      >> "results/llm_logs/${name}.log" 2>&1
    tail -1 "results/llm_logs/${name}.log"
    touch "results/llm/.done_${name}"
  done
done
echo "grid finished $(date '+%H:%M:%S')"
