#!/usr/bin/env bash
# Full slide-deck pipeline for this repo: PDF + transcript → style.json, project_*, MP4.
# Run from anywhere:  bash run_lecture17_pipeline.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
PDF="$ROOT/Lecture_17_AI_screenplays.pdf"
TRANSCRIPT="$ROOT/lecture_materials/Lecture_17_transcript.txt"
if [[ ! -f "$PDF" ]]; then
  echo "Missing PDF: $PDF" >&2
  echo "Put Lecture_17_AI_screenplays.pdf in the repo root (next to this script)." >&2
  exit 1
fi
if [[ ! -f "$TRANSCRIPT" ]]; then
  echo "Missing transcript: $TRANSCRIPT" >&2
  exit 1
fi
if [[ -x "$ROOT/.venv/bin/python" ]]; then PY="$ROOT/.venv/bin/python"; else PY="python3"; fi
exec "$PY" "$ROOT/run_slide_deck_pipeline.py" \
  --pdf "$PDF" \
  --transcript "$TRANSCRIPT" \
  --repo-root "$ROOT"
