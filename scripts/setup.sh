#!/usr/bin/env bash
# One-time setup, macOS or Linux: finds Python 3.11 or later (installs 3.12 with Homebrew if needed),
# creates .venv, installs Talanton with its extras, then runs `talanton doctor`.
#   bash scripts/setup.sh            full check, online sources included
#   bash scripts/setup.sh --offline  skip the online checks
set -euo pipefail
cd "$(dirname "$0")/.."

recent() { "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; }
find_python() {
  for c in python3.13 python3.12 python3.11 /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3.12 \
           /opt/homebrew/bin/python3.11 /usr/local/bin/python3.12 /usr/local/bin/python3.11 python3; do
    if command -v "$c" >/dev/null 2>&1 && recent "$c"; then command -v "$c"; return 0; fi
  done
  return 1
}

if ! PY=$(find_python); then
  echo "No Python 3.11 or later on this computer (Talanton needs it; macOS ships 3.9)."
  if command -v brew >/dev/null 2>&1; then
    echo "Installing Python 3.12 with Homebrew..."
    brew install python@3.12
    PY=$(find_python) || { echo "Python 3.12 installed but not found: open a new terminal and run this script again."; exit 1; }
  else
    echo "Install Homebrew (https://brew.sh), then: brew install python@3.12, then run this script again."
    exit 1
  fi
fi
echo "Python: $PY ($("$PY" --version))"

if [ -x .venv/bin/python ] && ! recent .venv/bin/python; then
  echo "The existing .venv uses an old Python: recreating it."
  rm -rf .venv
fi
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -e ".[market,app,dev]"
echo "Talanton installed in .venv"

if [ ! -f .env ] && [ -f .env.example ]; then
  cp .env.example .env
  echo "Created .env from .env.example: put your name and email in TALANTON_CONTACT (the SEC asks for it)."
fi

.venv/bin/talanton doctor "$@" || true
echo
echo "Start the app:  source .venv/bin/activate && talanton app"
