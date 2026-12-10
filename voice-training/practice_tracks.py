"""Practice tracks for a choir piece, sung by the trained voice: every voice of a MusicXML score is
rendered (musicxml_score.py, render.py), then mixed per voice as
  NAME-allein   the voice alone
  NAME-betont   the voice loud in the middle, the others softer, spread left and right
  NAME-ohne     all the others (to sing along)
  tutti         all voices, even
as MP3 files in OUT_DIR.

  python practice_tracks.py SCORE.musicxml OUT_DIR --model ONNX_DIR --vocoder VOCODER_DIR --diffsinger DIR
        [--lang en] [--fix ot=of] [--parts P1,P5] [--keep-wav]
"""
import argparse, os, re, subprocess, sys
import xml.etree.ElementTree as ET
import numpy as np
import soundfile as sf

HERE = os.path.dirname(os.path.abspath(__file__))


def slug(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-') or 'stimme'


def pan(x: np.ndarray, where: float) -> np.ndarray:
    """Mono to stereo, where = -1 (left) … 1 (right), equal power."""
    angle = (where + 1) * np.pi / 4
    return np.stack([x * np.cos(angle), x * np.sin(angle)], axis=1)


def mp3(path_wav: str, path_mp3: str):
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', path_wav, '-b:a', '192k', path_mp3], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('score')
    ap.add_argument('out')
    ap.add_argument('--model', required=True)
    ap.add_argument('--vocoder', required=True)
    ap.add_argument('--diffsinger', required=True)
    ap.add_argument('--lang', default='en')
    ap.add_argument('--fix', action='append', default=[])
    ap.add_argument('--swing', type=float, help='0.667 for swung eighths (2:1)')
    ap.add_argument('--tempo', type=float, help='quarter notes per minute (where the score has none, or to change it)')
    ap.add_argument('--parts', help='part ids to render (default: all)')
    ap.add_argument('--keep-wav', action='store_true')
    ap.add_argument('--tutti-only', action='store_true', help='only the mix of all voices')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    root = ET.parse(a.score).getroot()
    parts = [(sp.get('id'), sp.findtext('part-name') or sp.get('id')) for sp in root.iter('score-part')]
    if a.parts:
        keep = a.parts.split(',')
        parts = [p for p in parts if p[0] in keep]
    tracks = {}
    for pid, name in parts:
        stem = os.path.join(a.out, slug(name))
        fixes = sum((['--fix', f] for f in a.fix), [])
        tempo = (['--tempo', str(a.tempo)] if a.tempo else []) + (['--swing', str(a.swing)] if a.swing else [])
        subprocess.run([sys.executable, os.path.join(HERE, 'musicxml_score.py'), a.score, pid, stem + '.txt', '--lang', a.lang, *fixes, *tempo],
                       check=True, stdout=subprocess.DEVNULL)
        subprocess.run([sys.executable, os.path.join(HERE, 'render.py'), stem + '.txt', stem + '.wav', '--model', a.model,
                        '--vocoder', a.vocoder, '--diffsinger', a.diffsinger], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        x, sr = sf.read(stem + '.wav')
        # Even loudness per voice (RMS of the sung part), so no voice drowns the others.
        loud = x[np.abs(x) > 0.01]
        x = x / (np.sqrt(np.mean(loud ** 2)) if len(loud) else 1.0) * 0.1
        tracks[name] = x
        print(f'{name}: {len(x) / sr:.1f} s', flush=True)
    n = max(len(x) for x in tracks.values())
    names = list(tracks)
    spread = {nm: (-0.8 + 1.6 * i / max(1, len(names) - 1)) for i, nm in enumerate(names)}

    def write(path, mix):
        mix = mix / max(1e-9, np.abs(mix).max()) * 0.89
        sf.write(path + '.wav', mix, sr)
        mp3(path + '.wav', path + '.mp3')
        if not a.keep_wav:
            os.remove(path + '.wav')

    def padded(x):
        return np.pad(x, (0, n - len(x)))

    write(os.path.join(a.out, 'tutti'), sum(pan(padded(tracks[nm]), spread[nm]) for nm in names))
    for nm in ([] if a.tutti_only else names):
        stem = os.path.join(a.out, slug(nm))
        write(stem + '-allein', pan(padded(tracks[nm]), 0.0))
        others = [o for o in names if o != nm]
        write(stem + '-betont', pan(padded(tracks[nm]) * 2.0, 0.0) + sum(pan(padded(tracks[o]) * 0.5, spread[o]) for o in others))
        if others:
            write(stem + '-ohne', sum(pan(padded(tracks[o]), spread[o]) for o in others))
        if not a.keep_wav and os.path.exists(stem + '.wav'):
            os.remove(stem + '.wav')
    print('done:', a.out)


if __name__ == '__main__':
    main()
