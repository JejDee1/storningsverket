#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$ROOT"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e .
[ -f config.yaml ] || cp config.example.yaml config.yaml
mkdir -p data
echo "Dashboard: http://127.0.0.1:8000"
exec .venv/bin/python -m storningsverket serve
