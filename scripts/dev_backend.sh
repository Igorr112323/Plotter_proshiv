#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [ ! -d .venv ]; then python3 -m venv .venv; fi
.venv/bin/pip install -r requirements-dev.txt
exec .venv/bin/python -m backend.main --server --host 127.0.0.1 --port 8765
