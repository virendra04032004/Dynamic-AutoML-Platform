#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "Python 3.11 or newer is required."; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ required"'
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv || { echo "On Linux Mint, install python3-venv: sudo apt install python3-venv"; exit 1; }
fi
REQ_HASH="$(sha256sum backend/requirements.txt | cut -d' ' -f1)"
if [ ! -f .venv/.forma-requirements ] || [ "$(cat .venv/.forma-requirements)" != "$REQ_HASH" ]; then
  .venv/bin/python -m pip install -r backend/requirements.txt
  echo "$REQ_HASH" > .venv/.forma-requirements
fi
if [ ! -f frontend/dist/index.html ]; then
  command -v npm >/dev/null || { echo "Node.js 20+ and npm are required to rebuild the frontend."; exit 1; }
  (cd frontend && npm ci && npm run build)
fi
echo "Open http://127.0.0.1:8000 in your browser. Press Ctrl+C to stop."
cd backend
exec ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
