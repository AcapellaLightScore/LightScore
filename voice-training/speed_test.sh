#!/usr/bin/env bash
# How fast this computer sings, with and without the speedups (a few minutes). After ./setup_mac.sh.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
[ -d "$HERE/.local/venv" ] || { echo "Run ./setup_mac.sh first."; exit 1; }
# shellcheck disable=SC1091
source "$HERE/.local/venv/bin/activate"
exec python "$HERE/speed_test.py"
