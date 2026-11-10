#!/usr/bin/env bash
# Prepares a fresh checkout: Python environment, frontend build and a .env file.
# Needs Python 3.11 or newer, Node 20 or newer, and Tesseract for scanned PDFs.
# Without those, run scripts/bootstrap_toolchain.sh first. It needs no sudo.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
source "$ROOT/scripts/env.sh"

find_python() {
  for candidate in python3.13 python3.12 python3.11 python3; do
    if command -v "$candidate" >/dev/null 2>&1 &&
      "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
      command -v "$candidate"
      return 0
    fi
  done
  return 1
}

if [ ! -x backend/.venv/bin/python ]; then
  echo "==> Creating the Python environment"
  if [ -x .tools/uvenv/bin/uv ]; then
    .tools/uvenv/bin/uv venv --python 3.12 backend/.venv
  elif PY="$(find_python)"; then
    "$PY" -m venv backend/.venv
  else
    echo "Python 3.11 or newer was not found. Run scripts/bootstrap_toolchain.sh" >&2
    exit 1
  fi
fi

echo "==> Installing Python packages"
if [ -x .tools/uvenv/bin/uv ]; then
  VIRTUAL_ENV="$ROOT/backend/.venv" .tools/uvenv/bin/uv pip install -q -r backend/requirements.lock pytest pytest-cov
else
  backend/.venv/bin/python -m pip install -q --upgrade pip
  backend/.venv/bin/python -m pip install -q -r backend/requirements.lock pytest pytest-cov
fi

command -v npm >/dev/null 2>&1 || { echo "Node.js was not found. Run scripts/bootstrap_toolchain.sh" >&2; exit 1; }
echo "==> Installing and building the frontend"
(cd frontend && npm ci --no-audit --no-fund --silent && npm run build --silent)

[ -f .env ] || { cp .env.example .env; echo "==> Created .env"; }
command -v tesseract >/dev/null 2>&1 || [ -x .tools/conda/bin/tesseract ] ||
  echo "Note: Tesseract was not found, so scanned PDFs will go to review as unreadable."

echo
echo "Ready. Start the app with: make start"
