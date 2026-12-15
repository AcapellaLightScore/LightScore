#!/usr/bin/env bash
# One-time setup for rendering with the trained voice on this computer (macOS with Homebrew; Linux
# works too if espeak-ng, ffmpeg and Python 3.10+ are installed). Everything goes into
# voice-training/.local (git-ignored): a Python environment, DiffSinger's vocoder code and the models
# from the private Hugging Face bucket. At the end a test phrase is rendered.
#
#   cd voice-training && ./setup_mac.sh
#
# Needs a Hugging Face login with access to Emanorick93/lightscore-stimme (asked for if missing).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
LOCAL="$HERE/.local"
BUCKET=hf://buckets/Emanorick93/lightscore-stimme
mkdir -p "$LOCAL"
say() { printf '\n== %s\n' "$*"; }

say "System tools"
if [[ "$(uname)" == Darwin ]]; then
  command -v brew >/dev/null || { echo "Homebrew is missing: install it from https://brew.sh and run this again."; exit 1; }
  for p in espeak-ng ffmpeg python@3.12; do brew list "$p" >/dev/null 2>&1 || brew install "$p"; done
  PY=$(brew --prefix python@3.12)/bin/python3.12
else
  for c in espeak-ng ffmpeg git python3; do command -v "$c" >/dev/null || { echo "missing: $c (install it with your package manager)"; exit 1; }; done
  PY=python3
fi

say "Python environment ($LOCAL/venv)"
[ -d "$LOCAL/venv" ] || "$PY" -m venv "$LOCAL/venv"
# shellcheck disable=SC1091
source "$LOCAL/venv/bin/activate"
pip install -q --upgrade pip
pip install -q torch onnxruntime onnx soundfile "numpy<2" scipy matplotlib cmudict huggingface_hub lightning "librosa<0.10" pyyaml

say "DiffSinger (vocoder code, pinned)"
if [ ! -d "$LOCAL/DiffSinger" ]; then
  git clone -q https://github.com/openvpi/DiffSinger.git "$LOCAL/DiffSinger"
  git -C "$LOCAL/DiffSinger" checkout -q 17d8140
fi

say "Models from Hugging Face"
hf auth whoami >/dev/null 2>&1 || hf auth login
mkdir -p "$LOCAL/models/onnx" "$LOCAL/models/vocoder"
hf buckets sync "$BUCKET/bass-v1/onnx" "$LOCAL/models/onnx"
hf buckets sync "$BUCKET/vocoder-v1/vocoder" "$LOCAL/models/vocoder"
python "$HERE/torch_acoustic.py" prepare     # the acoustic model for the Apple GPU (weights only)

say "Test: one phrase"
mkdir -p "$HERE/ausgabe"
python "$HERE/render.py" "$HERE/scores/leise.txt" "$HERE/ausgabe/test-leise.wav" \
  --model "$LOCAL/models/onnx" --vocoder "$LOCAL/models/vocoder" --diffsinger "$LOCAL/DiffSinger" >/dev/null 2>&1
ls -la "$HERE/ausgabe/test-leise.wav"
say "Ready. Render a piece with:  ./sing.sh STUECK.musicxml --lang de"
[[ "$(uname)" == Darwin ]] && open "$HERE/ausgabe/test-leise.wav" || true
