#!/usr/bin/env bash
# Prepares Dehleez the first time, then starts him. Usage: ./start.sh
set -euo pipefail
cd "$(dirname "$0")"
./setup.sh
echo "Open http://localhost:8000 in your browser. Press Ctrl+C here to stop."
exec "${VENV:-$HOME/.venvs/dehleez}/bin/python" -m server.main
