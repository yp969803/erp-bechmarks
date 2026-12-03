#!/usr/bin/env bash
# Reproduce the benchmark pipeline. Stand-in configuration; see README.md.
#   bash demo.sh            tests, baseline check, cases, rules checker, scores, results.md (no paid calls)
#   RUN_LLM=1 bash demo.sh  also runs the two LLM checkers (282 calls to `claude -p`, about $5 at list price)
set -euo pipefail
cd "$(dirname "$0")"

echo "== 1. tests"
python3 -m unittest discover -s tests

echo "== 2. baseline must be clean"
python3 integrity.py > /dev/null && echo "baseline: 0 findings"

echo "== 3. regenerate cases and answer key (deterministic, seed 42)"
python3 generate.py

echo "== 4. rules checker (deterministic, k=3)"
python3 run_checkers.py --checker rules --split all --k 3

if [ "${RUN_LLM:-0}" = "1" ]; then
  echo "== 5. LLM checkers (needs the claude CLI, logged in)"
  python3 run_checkers.py --checker llm_config_only --split all --k 3
  python3 run_checkers.py --checker llm_with_requirements --split all --k 3
else
  echo "== 5. LLM checkers skipped (set RUN_LLM=1 to run them); saved findings are used if present"
fi

echo "== 6. score and write results"
python3 score.py --checker rules --checker llm_config_only --checker llm_with_requirements --split both --k 3 \
  --json results/scores_detail.json > results/scores_detail.md
python3 make_results.py --k 3
echo "done: results/results.md"
