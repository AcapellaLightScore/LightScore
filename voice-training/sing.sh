#!/usr/bin/env bash
# Renders every voice of a MusicXML score with the trained voice (after ./setup_mac.sh).
#
#   ./sing.sh STUECK.musicxml [--lang de|en] [--tempo 90] [--swing 0.667] [--tutti-only] [--fix alt=neu]
#
# Out: voice-training/ausgabe/STUECK/ with the tutti and, per voice, alone / emphasised / without
# (MP3), plus the single voices as WAV.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
LOCAL="$HERE/.local"
[ -d "$LOCAL/venv" ] || { echo "Run ./setup_mac.sh first."; exit 1; }
[ $# -ge 1 ] || { sed -n '2,8p' "$0"; exit 1; }
SCORE=$1; shift
NAME=$(basename "${SCORE%.*}")
OUT="$HERE/ausgabe/$NAME"
# shellcheck disable=SC1091
source "$LOCAL/venv/bin/activate"
# shellcheck disable=SC1091
source "$HERE/model.sh"
time python "$HERE/practice_tracks.py" "$SCORE" "$OUT" --keep-wav \
  --model "$MODEL" --vocoder "$LOCAL/models/vocoder" --diffsinger "$LOCAL/DiffSinger" "$@"
echo "Fertig: $OUT"
[[ "$(uname)" == Darwin ]] && open "$OUT" || true
