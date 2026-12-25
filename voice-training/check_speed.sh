#!/usr/bin/env bash
# Is singing as fast as it should be on this computer? About two minutes; changes nothing.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
[ -d "$HERE/.local/venv" ] || { echo "Run ./setup_mac.sh first."; exit 1; }
# shellcheck disable=SC1091
source "$HERE/.local/venv/bin/activate"
LOCAL="$HERE/.local"
# shellcheck disable=SC1091
source "$HERE/model.sh"
exec python "$HERE/check_speed.py" --model "$MODEL" "$@"
