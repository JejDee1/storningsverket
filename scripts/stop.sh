#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$ROOT"
if [ -x .venv/bin/python ]; then
  exec .venv/bin/python -m storningsverket stop
fi
exec python3 -m storningsverket stop
