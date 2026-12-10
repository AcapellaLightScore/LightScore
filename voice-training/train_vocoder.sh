#!/usr/bin/env bash
# Fine-tunes OpenVPI's PC-NSF-HiFiGAN community vocoder (2025.02) on the singer's own recordings, on a
# GPU machine (a Hugging Face Job). Inputs: $JOB/wavs (44.1 kHz segments, e.g. prepare.py's wavs/).
# Outputs to $OUT: checkpoints while training, and at the end vocoder/model.ckpt + config.json (the
# generator alone, the layout render.py and DiffSinger read). Resumes from checkpoints found in $OUT.
# The pretrained weights are CC BY-NC-SA 4.0 (OpenVPI): so is a fine-tune of them.
set -euo pipefail
JOB=${JOB:-$(cd "$(dirname "$0")" && pwd)}
OUT=${OUT:-/out}
UPDATES=${UPDATES:-30000}
mkdir -p "$OUT"
exec > >(tee -a "$OUT/train.log") 2>&1
echo "== $(date -u) start; GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo none)"
WORK=/tmp/sv
if [ ! -d "$WORK" ]; then
  git clone -q https://github.com/openvpi/SingingVocoders.git "$WORK"
  git -C "$WORK" checkout -q a930663
fi
cd "$WORK"
pip install -q "lightning~=2.3.0" "numpy<2" "librosa<0.10" praat-parselmouth==0.4.3 pyworld==0.3.4 tensorboard pyyaml scipy matplotlib tqdm
CKPT=/tmp/pc_nsf_hifigan_44.1k_hop512_128bin_2025.02.ckpt
if [ ! -f "$CKPT" ]; then
  curl -sL -o /tmp/ft.zip https://github.com/openvpi/SingingVocoders/releases/download/v1.0.0/pc_nsf_hifigan_44.1k_hop512_128bin_2025.02.zip
  python -c "import zipfile; zipfile.ZipFile('/tmp/ft.zip').extract('pc_nsf_hifigan_44.1k_hop512_128bin_2025.02.ckpt', '/tmp')"
fi
cat > configs/ft_lightscore.yaml <<EOF
base_config:
  - configs/ft_hifigan.yaml
data_input_path: [$JOB/wavs]
data_out_path: [/tmp/npz]
DataIndexPath: /tmp/index
val_num: 10
# A bass reaches G1 (49 Hz); the default floor of 65 Hz would cut it off.
f0_min: 40
f0_max: 1100
finetune_ckpt_path: $CKPT
max_updates: $UPDATES
val_check_interval: 2000
num_ckpt_keep: 3
EOF
# Few workers: each loads PyTorch, and nproc in a container may count the whole host.
[ -f /tmp/index/train ] || python process.py --config configs/ft_lightscore.yaml --num_cpu "${PREP_CPUS:-4}" --strx 1
# Earlier checkpoints come back from $OUT, so training resumes where it stopped.
mkdir -p checkpoints
[ -d "$OUT/checkpoints" ] && cp -rn "$OUT"/checkpoints/* checkpoints/ 2>/dev/null || true
python train.py --config configs/ft_lightscore.yaml --exp_name voc_ft --work_dir checkpoints &
pid=$!
while kill -0 $pid 2>/dev/null; do sleep 600; mkdir -p "$OUT/checkpoints"; cp -r checkpoints/voc_ft "$OUT/checkpoints/" 2>/dev/null || true; done
wait $pid
mkdir -p "$OUT/checkpoints"; cp -r checkpoints/voc_ft "$OUT/checkpoints/"
last=$(ls -t checkpoints/voc_ft/*.ckpt | head -1)
mkdir -p "$OUT/vocoder"
python export_ckpt.py --ckpt_path "$last" --save_path "$OUT/vocoder/model.ckpt" --work_dir checkpoints/voc_ft || echo "export failed"
[ -f "$OUT/vocoder/config.json" ] || cp checkpoints/voc_ft/config.json "$OUT/vocoder/" 2>/dev/null || true
echo "== $(date -u) done"
