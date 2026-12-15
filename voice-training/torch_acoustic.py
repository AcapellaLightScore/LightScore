"""The acoustic model (phones, timing and pitch -> spectrogram) in PyTorch, for the Apple GPU (MPS).

The ONNX export runs on the CPU only (CoreML aside); the same network from the training checkpoint
runs on the GPU. Built exactly as DiffSinger's exporter builds it (DiffSingerAcousticONNX), so given
the same noise it computes the same spectrogram as bass_acoustic.onnx (test: TorchAcousticParity).

  python torch_acoustic.py prepare     (once: fetches the checkpoint, keeps only the weights)

render.py --acoustic auto uses it when there is a GPU and the prepared model.
"""
import argparse, os, subprocess, sys, types

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL = os.path.join(HERE, '.local')
FOLDER = os.path.join(LOCAL, 'models', 'torch', 'acoustic')
SOURCE = 'hf://buckets/Emanorick93/lightscore-stimme/bass-v1/checkpoints/bass_acoustic'
STEPS = 100000
FILES = ['config.yaml', 'lang_map.json', 'dictionary-de.txt', 'dictionary-en.txt']


def gpu() -> str | None:
    import torch
    return 'mps' if getattr(torch.backends, 'mps', None) and torch.backends.mps.is_available() else None


def ready(folder: str = FOLDER) -> bool:
    return all(os.path.exists(os.path.join(folder, f)) for f in FILES + ['model.ckpt'])


class TorchAcoustic:
    """Same inputs and output as the ONNX acoustic model: run(None, feed) -> [mel [1, frames, 128]]."""
    def __init__(self, diffsinger_dir: str, device: str, folder: str = FOLDER):
        os.environ.setdefault('PYTORCH_ENABLE_MPS_FALLBACK', '1')
        import importlib.machinery, yaml, torch
        self.torch, self.device = torch, device
        sys.path.insert(0, diffsinger_dir)
        # Imported by DiffSinger's data tools only, never by the model: stand-ins spare installing them.
        for name in ('parselmouth', 'pyworld'):
            stub = types.ModuleType(name)
            stub.__spec__ = importlib.machinery.ModuleSpec(name, None)
            sys.modules.setdefault(name, stub)
        from utils.hparams import hparams
        with open(os.path.join(folder, 'config.yaml'), encoding='utf-8') as f:
            cfg = yaml.safe_load(f)
        cfg['work_dir'] = folder
        cfg['dictionaries'] = {k: os.path.join(folder, f'dictionary-{k}.txt') for k in cfg['dictionaries']}
        hparams.clear()
        hparams.update(cfg)
        from utils import load_ckpt
        from utils.phoneme_utils import load_phoneme_dictionary
        from deployment.modules.toplevel import DiffSingerAcousticONNX
        phones = load_phoneme_dictionary()
        model = DiffSingerAcousticONNX(
            vocab_size=len(phones), out_dims=hparams['audio_num_mel_bins'],
            cross_lingual_token_idx=sorted({phones.encode_one(p) for p in phones.cross_lingual_phonemes})).eval()
        load_ckpt(model, os.path.join(folder, 'model.ckpt'), prefix_in_ckpt='model', strict=True, device='cpu')
        self.model = model.to(device)

    def run(self, names, feed):
        torch = self.torch
        f = {k: torch.from_numpy(v).to(self.device) for k, v in feed.items() if k != 'steps'}
        with torch.no_grad():
            cond, aux = self.model.forward_fs2_aux(f['tokens'], f['durations'], f['f0'], {}, gender=f['gender'],
                                                   velocity=f['velocity'], languages=f['languages'])
            mel = self.model.forward_shallow_reflow(cond, aux, f['depth'], int(feed['steps']))
        return [mel.float().cpu().numpy()]


def prepare(folder: str = FOLDER):
    """Fetches the training checkpoint (550 MB, with the optimiser's state) and keeps the weights."""
    import torch
    os.makedirs(folder, exist_ok=True)
    for f in FILES:
        subprocess.run(['hf', 'buckets', 'cp', f'{SOURCE}/{f}', os.path.join(folder, f)], check=True)
    full = os.path.join(folder, f'model_ckpt_steps_{STEPS}.ckpt')
    if not os.path.exists(os.path.join(folder, 'model.ckpt')):
        subprocess.run(['hf', 'buckets', 'cp', f'{SOURCE}/model_ckpt_steps_{STEPS}.ckpt', full], check=True)
        ckpt = torch.load(full, map_location='cpu', weights_only=False)
        weights = {k: v for k, v in ckpt['state_dict'].items() if k.startswith('model.')}
        torch.save({'category': ckpt.get('category'), 'state_dict': weights}, os.path.join(folder, 'model.ckpt'))
        os.remove(full)
    print(f'ready: {folder}')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('command', choices=['prepare'])
    ap.add_argument('--folder', default=FOLDER)
    a = ap.parse_args()
    prepare(a.folder)
