#!/usr/bin/env bash
# How fast this computer sings, with and without the speedups (a few minutes; the first time it also
# fetches the acoustic model for the GPU, 550 MB). After ./setup_mac.sh.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
[ -d "$HERE/.local/venv" ] || { echo "Run ./setup_mac.sh first."; exit 1; }
# shellcheck disable=SC1091
source "$HERE/.local/venv/bin/activate"
cd "$HERE"
python -c "import onnx, lightning, librosa, yaml" 2>/dev/null || pip install -q onnx lightning "librosa<0.10" pyyaml "numpy<2"
python -c "import torch_acoustic as t, sys; sys.exit(0 if t.ready() else 1)" 2>/dev/null || {
  pip install -q -U huggingface_hub   # a recent hf: buckets cp
  python torch_acoustic.py prepare
}
exec python "$HERE/speed_test.py" "$@"
