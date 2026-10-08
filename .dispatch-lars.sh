#!/bin/bash
# Dispatch Lars: RDO installer TList range-error fix (2026-10-08)
# Two-tier retry: best FREE model first, then paid crash-stop.
set -uo pipefail
cd /tmp/rdo-inspect || exit 1
export GEMINI_API_KEY="$(cat /home/goblin/.openclaw/workspace/.secrets/gemini-key)"
export GOOGLE_GENERATIVE_AI_API_KEY="$GEMINI_API_KEY"
export GROQ_API_KEY="$(cat /home/goblin/.openclaw/workspace/.secrets/groq-key)"
export OPENROUTER_API_KEY="$(cat /home/goblin/.openclaw/workspace/.secrets/openrouter-key)"

BRIEF="$(cat /home/goblin/.openclaw/workspace/review/brief-2026-10-08-rdo-installer-range-error.md)"

echo "=== dispatch: $(date -u +%FT%TZ) ==="

run_with() {
  local model="$1"
  echo "--- trying $model at $(date -u +%FT%TZ) ---"
  timeout 900 opencode run --agent lars --model "$model" "$BRIEF" 2>&1
  return $?
}

if run_with "google/gemini-3.6-flash"; then
  echo "=== SUCCESS via google/gemini-3.6-flash $(date -u +%FT%TZ) ==="
  exit 0
fi
echo "!!! gemini failed, paid retry (tier 2) ..."
if run_with "openrouter/deepseek/deepseek-v4.1-flash"; then
  echo "=== SUCCESS via openrouter/deepseek/deepseek-v4.1-flash $(date -u +%FT%TZ) ==="
  exit 0
fi
echo "=== BOTH MODELS FAILED $(date -u +%FT%TZ) ==="
exit 1
