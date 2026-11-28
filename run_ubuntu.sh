#!/usr/bin/env bash
# TRACON 2026 launcher for Ubuntu / Debian / Raspberry Pi OS
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "Creating Python environment..."
  if ! python3 -m venv .venv; then
    echo "Missing venv support. Run:  sudo apt install python3-venv python3-pip"
    exit 1
  fi
fi
if [ ! -f .venv/installed.txt ]; then
  echo "Installing pygame-ce..."
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
  echo ok > .venv/installed.txt
fi
exec .venv/bin/python main.py "$@"
