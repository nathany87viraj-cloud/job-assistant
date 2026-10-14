#!/bin/bash
# One-time setup. Double-click this file in Finder (or run ./setup.command).
cd "$(dirname "$0")" || exit 1
echo "Setting up the job assistant in: $(pwd)"
if ! command -v python3 >/dev/null; then
  echo "Python 3 is not installed. Download it from https://www.python.org/downloads/ and run this again."
  exit 1
fi
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -r requirements.txt
chmod +x jobs
echo ""
echo "✅ Setup complete. Try:  ./jobs status"
