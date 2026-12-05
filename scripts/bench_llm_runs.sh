#!/usr/bin/env bash
# Dev-only LLM benchmark runs (A4 full system, A6 rewrite and draft) for the local models other than the
# frozen qwen2.5:latest, whose dev runs already exist. Each model writes to its own folders (TM_RUN_TAG).
# The spent test sets are not touched.
set -u
cd "$(dirname "$0")/.."
export PYTHONPATH=src PYTHONIOENCODING=utf-8
PY=.venv/Scripts/python
unload() { curl -s localhost:11434/api/generate -d "{\"model\":\"$1\",\"keep_alive\":0}" >/dev/null; }
N_A4=${N_A4:-12}
for m in llama3.1:8b llama3.2:3b; do
  tag="@${m/:/_}"
  export TM_LLM=$m TM_RUN_TAG=$tag
  echo "== $m: A4 rag_schema on $N_A4 dev applications"
  $PY scripts/a4_generate.py --set dev --cond rag_schema --limit "$N_A4"
  unload "$m"
  echo "== $m: A4 verify + fix"
  $PY scripts/a4_verify.py "data/a4/runs/dev/rag_schema${tag}_s42" --fix
  unload "$m"
  echo "== $m: A6 rewrite"
  $PY scripts/a6_rewrite.py propose --set dev; unload "$m"
  $PY scripts/a6_rewrite.py check --set dev
  $PY scripts/a6_rewrite.py score --set dev
  echo "== $m: A6 draft"
  $PY scripts/a6_draft.py draft --set dev; unload "$m"
  $PY scripts/a6_draft.py check --set dev
  $PY scripts/a6_draft.py score --set dev
done
unset TM_LLM TM_RUN_TAG
echo "== A2 encoders"
$PY scripts/bench_a2.py
echo "== all done"
