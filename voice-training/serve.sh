#!/usr/bin/env bash
# Starts the local render service for the app (after ./setup_mac.sh): http://127.0.0.1:8765
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
[ -d "$HERE/.local/venv" ] || { echo "Run ./setup_mac.sh first."; exit 1; }
# shellcheck disable=SC1091
source "$HERE/.local/venv/bin/activate"
LOCAL="$HERE/.local"
# shellcheck disable=SC1091
source "$HERE/model.sh"
exec python "$HERE/render_service.py" --model "$MODEL" "$@"
