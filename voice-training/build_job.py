"""Builds a DiffSinger training job from prepared datasets (prepare.py): the data split by language
(one speaker across both, as DiffSinger recommends), the dictionaries, the acoustic and variance
configs, and train.sh, which runs the whole training on a GPU machine and writes checkpoints and the
ONNX export to /out.

  python build_job.py JOB_DIR --voice bass=PREPARED_DIR [--voice tenor=...] [--updates 100000]

The configs follow DiffSinger's templates (configs/templates) at the commit pinned in train.sh.
"""
import argparse, csv, os, shutil, sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from phones import ARPA, GERMAN  # noqa: E402

DIFFSINGER_COMMIT = '17d8140'

# The same sound in both languages: one embedding, told apart by the language id.
MERGED = [
    ('m', 'm'), ('n', 'n'), ('ŋ', 'ng'), ('f', 'f'), ('v', 'v'), ('s', 's'), ('z', 'z'), ('ʃ', 'sh'), ('ʒ', 'zh'),
    ('tʃ', 'ch'), ('dʒ', 'jh'), ('b', 'b'), ('d', 'd'), ('ɡ', 'g'), ('p', 'p'), ('t', 't'), ('k', 'k'), ('h', 'hh'),
    ('l', 'l'), ('j', 'y'), ('aj', 'ay'), ('aw', 'aw'), ('iː', 'iy'), ('ɪ', 'ih'), ('ɛ', 'eh'), ('ʊ', 'uh'), ('uː', 'uw'),
    ('ɔʏ', 'oy'), ('ʔ', 'q'), ('ə', 'ax'),
]


def de_phones():
    out = set(GERMAN) - {'pʰ', 'tʰ', 'kʰ', 'cʰ', 'c', 'ɟ', 'n̩', 'm̩', 'l̩', 'ɫ', 'ɱ'}
    return sorted(out)


def en_phones():
    return sorted(ARPA)


def yaml_list(items, indent):
    pad = ' ' * indent
    return ''.join(f'{pad}- {i}\n' for i in items)


def datasets_block(parts):
    out = ''
    for (voice, lang), info in parts.items():
        tests = yaml_list(info['test'], 6) if info['test'] else ''
        out += f"  - raw_data_dir: data/{voice}_{lang}/raw\n    speaker: {voice}\n    spk_id: {info['spk']}\n    language: {lang}\n    test_prefixes:" + ('\n' + tests if tests else ' []\n')
    return out


COMMON = """dictionaries:
  de: dictionaries/de.txt
  en: dictionaries/en.txt
extra_phonemes: []
merged_phoneme_groups:
{merged}
datasets:
{datasets}
binary_data_dir: data/binary_{kind}
binarization_args:
  num_workers: 0
pe: parselmouth
# A bass reaches G1 (49 Hz); DiffSinger's default floor is 65 Hz (C2) and would cut those notes off.
f0_min: 40
f0_max: 1100
use_lang_id: true
num_lang: 2
use_spk_id: {use_spk}
num_spk: {num_spk}
"""

ACOUSTIC = """base_config:
  - configs/acoustic.yaml

{common}
vocoder: NsfHifiGAN
vocoder_ckpt: checkpoints/vocoder/model.ckpt
val_with_vocoder: false

use_energy_embed: false
use_breathiness_embed: {style}
use_voicing_embed: {style}
use_tension_embed: {style}
use_key_shift_embed: true
use_speed_embed: true

augmentation_args:
  random_pitch_shifting:
    enabled: true
    range: [-5., 5.]
    scale: 0.75
  fixed_pitch_shifting:
    enabled: false
    targets: [-5., 5.]
    scale: 0.5
  random_time_stretching:
    enabled: true
    range: [0.5, 2.]
    scale: 0.75

max_batch_frames: 50000
max_batch_size: 64
max_updates: {updates}
val_check_interval: {val_acoustic}
num_ckpt_keep: 4
permanent_ckpt_start: {permanent}
permanent_ckpt_interval: 20000
pl_trainer_precision: '16-mixed'
"""

VARIANCE = """base_config:
  - configs/variance.yaml

{common}
predict_dur: true
predict_pitch: true
predict_energy: false
predict_breathiness: {style}
predict_voicing: {style}
predict_tension: {style}
use_melody_encoder: true

max_batch_frames: 80000
max_batch_size: 48
max_updates: {updates}
val_check_interval: {val_variance}
num_ckpt_keep: 4
pl_trainer_precision: '16-mixed'
"""

TRAIN_SH = r"""#!/usr/bin/env bash
# Trains the voice on a GPU machine (a Hugging Face Job, Colab, any CUDA box with PyTorch).
# Inputs: this folder at $JOB (default: the folder this script is in). Outputs to $OUT (default /out):
# checkpoints, logs and the ONNX export. Steps already done (found in $OUT) are skipped, so a run that
# stopped can simply be started again.
set -euo pipefail
JOB=${JOB:-$(cd "$(dirname "$0")" && pwd)}
OUT=${OUT:-/out}
STEPS=${STEPS:-acoustic,variance,export}
mkdir -p "$OUT"
exec > >(tee -a "$OUT/train.log") 2>&1
echo "== $(date -u) start; GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo none)"
WORK=/tmp/diffsinger
if [ ! -d "$WORK" ]; then
  git clone -q https://github.com/openvpi/DiffSinger.git "$WORK"
  git -C "$WORK" checkout -q __COMMIT__
fi
cp -r "$JOB"/data "$JOB"/dictionaries "$WORK"/
cp "$JOB"/configs/*.yaml "$WORK"/configs/
cd "$WORK"
pip install -q -r requirements.txt
# Newer onnxsim writes metadata that onnx then refuses to merge in the export (seen with onnx 1.23 / onnxsim 0.8.1).
pip install -q onnxsim==0.6.5
mkdir -p checkpoints
# Splits breath from tone in the recordings (breathiness, voicing, tension are measured on it).
[ -d "$JOB/vr" ] && cp -r "$JOB/vr" checkpoints/
# The trained model this one continues from, if any.
[ -d "$JOB/finetune" ] && cp -r "$JOB/finetune" checkpoints/
# Earlier checkpoints come back from $OUT, so training resumes where it stopped.
[ -d "$OUT/checkpoints" ] && cp -rn "$OUT"/checkpoints/* checkpoints/ 2>/dev/null || true
run() {  # kind
  local kind=$1 exp=__VOICE___$1
  if [ -f "$OUT/done-$kind" ]; then echo "== $kind already trained"; return; fi
  [ -d "data/binary_$kind" ] || python scripts/binarize.py --config "configs/${kind}_job.yaml"
  python scripts/train.py --config "configs/${kind}_job.yaml" --exp_name "$exp" &
  local pid=$!
  # Copy checkpoints out every 20 minutes while training (a stopped run loses at most that).
  while kill -0 $pid 2>/dev/null; do
    for _ in $(seq 120); do kill -0 $pid 2>/dev/null || break; sleep 10; done
    mkdir -p "$OUT/checkpoints"; cp -r "checkpoints/$exp" "$OUT/checkpoints/" 2>/dev/null || true
  done
  wait $pid
  mkdir -p "$OUT/checkpoints"; cp -r "checkpoints/$exp" "$OUT/checkpoints/"
  touch "$OUT/done-$kind"
}
[[ $STEPS == *acoustic* ]] && run acoustic
[[ $STEPS == *variance* ]] && run variance
if [[ $STEPS == *export* ]]; then
  mkdir -p "$OUT/onnx"
  python scripts/export.py acoustic --exp __VOICE___acoustic --out "$OUT/onnx/acoustic" || echo "acoustic export failed"
  python scripts/export.py variance --exp __VOICE___variance --out "$OUT/onnx/variance" || echo "variance export failed"
fi
echo "== $(date -u) done"
"""


FINETUNE = """
# Continues from a trained model instead of starting at zero: all voices' data again, at a lower rate.
finetune_enabled: true
finetune_ckpt_path: checkpoints/finetune/{kind}.ckpt
finetune_ignored_params: []
finetune_strict_shapes: true
optimizer_args:
  lr: 0.00015
lr_scheduler_args:
  step_size: {step}
  gamma: 0.8
"""


def start_from(ckpt, out, num_spk, like):
    """The weights of a trained model with room for more voices: each new one starts as a copy of voice `like`."""
    import torch
    c = torch.load(ckpt, map_location='cpu', weights_only=False)
    sd = c['state_dict']
    key = next(k for k in sd if k.endswith('spk_embed.weight'))
    old = sd[key]
    if len(old) >= num_spk:
        raise SystemExit(f'{ckpt} already has {len(old)} voices')
    sd[key] = torch.cat([old] + [old[like:like + 1]] * (num_spk - len(old)))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    torch.save({'state_dict': sd, 'category': c['category']}, out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job')
    ap.add_argument('--voice', action='append', required=True, help='name=PREPARED_DIR')
    ap.add_argument('--updates', type=int, default=100000)
    ap.add_argument('--variance-updates', type=int, default=80000)
    ap.add_argument('--vr', help='folder with model.pt and config.yaml of the harmonic-noise separator (yxlllc/vocal-remover, '
                    'release hnsep_240512): the voice also learns breathiness, voicing and tension, to be turned up or down when it sings')
    ap.add_argument('--from-acoustic', help='checkpoint of a trained model to add the last voices to (the first ones in its order)')
    ap.add_argument('--from-variance', help='the same for the variance model')
    ap.add_argument('--like', type=int, default=0, help='number of the trained voice a new one starts from')
    a = ap.parse_args()
    if bool(a.from_acoustic) != bool(a.from_variance):
        raise SystemExit('--from-acoustic and --from-variance go together')
    job = a.job
    os.makedirs(os.path.join(job, 'configs'), exist_ok=True)
    os.makedirs(os.path.join(job, 'dictionaries'), exist_ok=True)
    parts = {}
    used = defaultdict(set)
    has_breath = False
    voices = [v.split('=', 1) for v in a.voice]
    for spk, (voice, prepared) in enumerate(voices):
        rows = list(csv.DictReader(open(os.path.join(prepared, 'transcriptions.csv'), encoding='utf-8')))
        by_lang = defaultdict(list)
        for r in rows:
            langs = [p.split('/')[0] for p in r['ph_seq'].split() if '/' in p]
            lang = max(set(langs), key=langs.count) if langs else 'de'
            by_lang[lang].append(r)
            has_breath = has_breath or 'AP' in r['ph_seq'].split()
            for p in r['ph_seq'].split():
                if '/' in p:
                    l, ph = p.split('/', 1)
                    used[l].add(ph)
        for lang, items in by_lang.items():
            raw = os.path.join(job, 'data', f'{voice}_{lang}', 'raw')
            os.makedirs(os.path.join(raw, 'wavs'), exist_ok=True)
            with open(os.path.join(raw, 'transcriptions.csv'), 'w', newline='', encoding='utf-8') as f:
                w = csv.DictWriter(f, fieldnames=list(items[0].keys()))
                w.writeheader()
                w.writerows(items)
            for r in items:
                shutil.copy2(os.path.join(prepared, 'wavs', r['name'] + '.wav'), os.path.join(raw, 'wavs', r['name'] + '.wav'))
            # A few segments spread through the set are held out for validation (one in twenty, up to five).
            n = 0 if len(items) < 3 else max(1, min(5, len(items) // 20))
            idx = [round((k + 0.5) * len(items) / n) for k in range(n)] if n else []
            parts[(voice, lang)] = {'spk': spk, 'test': [items[min(i, len(items) - 1)]['name'] for i in idx]}
    if not any(p['test'] for p in parts.values()):
        raise SystemExit('too little data: no segment can be held out for validation')
    # Dictionaries: every phone sung, as its own entry (the words are turned into phones by g2p.py).
    # DiffSinger wants each phone of its set to occur in the data, so only those sung are listed.
    for lang in ('de', 'en'):
        with open(os.path.join(job, 'dictionaries', f'{lang}.txt'), 'w', encoding='utf-8') as f:
            for ph in sorted(used[lang]):
                f.write(f'{ph}\t{ph}\n')
    if not has_breath:
        raise SystemExit('no breath (AP) found in the data: DiffSinger needs at least one')
    style = str(bool(a.vr)).lower()
    if a.vr:
        os.makedirs(os.path.join(job, 'vr'), exist_ok=True)
        for f in ('model.pt', 'config.yaml'):
            shutil.copy2(os.path.join(a.vr, f), os.path.join(job, 'vr', f))
    merged = ''.join(f'  - [de/{d}, en/{e}]\n' for d, e in MERGED if d in used['de'] and e in used['en'])
    common = COMMON.format(merged=merged, datasets=datasets_block(parts), use_spk=str(len(voices) > 1).lower(), num_spk=len(voices), kind='{kind}')
    with open(os.path.join(job, 'configs', 'acoustic_job.yaml'), 'w', encoding='utf-8') as f:
        f.write(ACOUSTIC.format(style=style, common=common.replace('{kind}', 'acoustic'), updates=a.updates, permanent=max(20000, a.updates // 2),
                                val_acoustic=min(4000, max(50, a.updates // 3))))
    with open(os.path.join(job, 'configs', 'variance_job.yaml'), 'w', encoding='utf-8') as f:
        f.write(VARIANCE.format(style=style, common=common.replace('{kind}', 'variance'), updates=a.variance_updates,
                                val_variance=min(2000, max(50, a.variance_updates // 3))))
    if a.from_acoustic:
        for kind, ckpt, updates in (('acoustic', a.from_acoustic, a.updates), ('variance', a.from_variance, a.variance_updates)):
            start_from(ckpt, os.path.join(job, 'finetune', f'{kind}.ckpt'), len(voices), a.like)
            with open(os.path.join(job, 'configs', f'{kind}_job.yaml'), 'a', encoding='utf-8') as f:
                f.write(FINETUNE.format(kind=kind, step=max(1, updates // 10)))
    with open(os.path.join(job, 'train.sh'), 'w') as f:
        f.write(TRAIN_SH.replace('__COMMIT__', DIFFSINGER_COMMIT).replace('__VOICE__', voices[0][0] if len(voices) == 1 else 'voices'))
    os.chmod(os.path.join(job, 'train.sh'), 0o755)
    print({k: len(os.listdir(os.path.join(job, 'data', f'{k[0]}_{k[1]}', 'raw', 'wavs'))) for k in parts})


if __name__ == '__main__':
    main()
