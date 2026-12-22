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
# The app's starting tones in Frederick's voice (du.py), into the app next door: they are private, so not in its
# repository. Without them the app synthesizes the tones, so nothing here stops the service.
TONES="${LIGHTSCORE_APP:-$HERE/../../LightScore-gesang}/public/samples"
if [ -d "$TONES" ] && [ ! -f "$TONES/du/.starttones-v1" ]; then
  mkdir -p "$TONES/du"
  if hf buckets sync "hf://buckets/Emanorick93/lightscore-stimme/starttones-v1" "$TONES/du" && ls "$TONES"/du/d72.mp3 >/dev/null 2>&1; then
    touch "$TONES/du/.starttones-v1"
  else
    echo "Starting tones not fetched; tried again at the next start."
  fi
fi
exec python "$HERE/render_service.py" --model "$MODEL" "$@"
