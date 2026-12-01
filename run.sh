#!/usr/bin/env bash
# Gate-pass discovery -> output/result.json. No arguments.
set -euo pipefail
cd "$(dirname "$0")"

PY=python3
command -v python3 >/dev/null 2>&1 || PY=python

# jsonschema is the only hard dependency; install quietly if it is missing.
"$PY" -c "import jsonschema" 2>/dev/null || "$PY" -m pip install -q "jsonschema>=4" || true

"$PY" solve.py

if [ ! -f output/result.json ]; then
  echo "run.sh: output/result.json was not produced" >&2
  exit 1
fi

echo "run.sh: wrote output/result.json"
