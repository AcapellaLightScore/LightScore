"""Moves words between neighbouring takes where the transcript's word times put them on the wrong side
of a cut. split_session.py assigns each word to a take by its start time; a transcript that is off by
a phrase at a cut (Gemini now and then is) leaves the take with words it does not contain and its
neighbour without words it does: the aligner then squeezes text into the wrong audio.

For each pair of neighbouring takes of a song, every shift of up to --max-shift words across the cut is
tried; the phone recogniser scores how well each take's audio carries its text (forced-alignment
log-probability), and the best shift wins if it beats the transcript's own cut by --margin.

  python repair_takes.py RECORDINGS_DIR [--max-shift 6] [--margin 4] [--dry-run]

RECORDINGS_DIR is the layout split_session.py writes (de/, en/, texte/). The take texts are rewritten
in place (one line each); the old texts are kept in texte-vor-reparatur/, and repairs.tsv lists every move.
"""
import argparse, csv, glob, os, re, shutil, sys
import numpy as np
import soundfile as sf
import torch, torchaudio

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from align import Aligner  # noqa: E402
from g2p import G2P, fetch_german_dict, words_of  # noqa: E402

TAKE = re.compile(r'^(.*)-(\d+)$')


def score(al: Aligner, g2p: G2P, em: torch.Tensor, raw: list[str], hint: str) -> float:
    """Total log-probability of the best path of `raw`'s phones through the emissions."""
    ws = [w for r in raw for w in words_of(r)]
    if not ws:
        return -np.inf
    lang = g2p.language(ws, hint)
    toks = [t for w in ws for t in g2p.word(w, lang)[1]]
    flat = [i for tok in al.tokens(toks) for i in tok]
    if not flat or len(flat) > em.shape[0]:
        return -np.inf
    try:
        _, sc = torchaudio.functional.forced_align(em[None], torch.tensor([flat], dtype=torch.int32), blank=al.blank)
    except RuntimeError:
        return -np.inf
    return float(sc.sum())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('recordings')
    ap.add_argument('--max-shift', type=int, default=6)
    ap.add_argument('--margin', type=float, default=4.0, help='log-probability a shift must gain to be made')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--cache', default=os.path.expanduser('~/.cache/lightscore-voice'))
    a = ap.parse_args()

    root = a.recordings
    texts = os.path.join(root, 'texte')
    audio = {os.path.splitext(os.path.basename(p))[0]: p for p in glob.glob(os.path.join(root, '*', '*.wav'))}
    takes: dict[str, list[tuple[int, str]]] = {}
    for p in sorted(glob.glob(os.path.join(texts, '*.txt'))):
        stem = os.path.splitext(os.path.basename(p))[0]
        m = TAKE.match(stem)
        if m and stem in audio:
            takes.setdefault(m.group(1), []).append((int(m.group(2)), stem))
    al, g2p = Aligner(), G2P(fetch_german_dict(a.cache))
    text = {s: open(os.path.join(texts, s + '.txt'), encoding='utf-8').read().split() for ts in takes.values() for _, s in ts}
    moves = []
    for song, ts in sorted(takes.items()):
        ts.sort()
        em = {}
        for _, s in ts:
            x, sr = sf.read(audio[s], dtype='float32', always_2d=True)
            em[s] = al.emissions(x.mean(axis=1), sr)
        hint = {s: os.path.basename(os.path.dirname(audio[s])) for _, s in ts}
        for (pa, A), (pb, B) in zip(ts, ts[1:]):
            if pb != pa + 1:
                continue
            ta, tb = text[A], text[B]
            base = score(al, g2p, em[A], ta, hint[A]) + score(al, g2p, em[B], tb, hint[B])
            best, best_k = base, 0
            for k in range(-a.max_shift, a.max_shift + 1):
                if k == 0 or (k > 0 and k >= len(ta)) or (k < 0 and -k >= len(tb)):
                    continue
                na, nb = (ta[:-k], ta[-k:] + tb) if k > 0 else (ta + tb[:-k], tb[-k:])
                s = score(al, g2p, em[A], na, hint[A]) + score(al, g2p, em[B], nb, hint[B])
                if s > best:
                    best, best_k = s, k
            if best_k and best - base >= a.margin:
                k = best_k
                moved = ta[-k:] if k > 0 else tb[:-k]
                text[A], text[B] = (ta[:-k], ta[-k:] + tb) if k > 0 else (ta + tb[:-k], tb[-k:])
                moves.append({'from': A if k > 0 else B, 'to': B if k > 0 else A, 'words': ' '.join(moved), 'gain': f'{best - base:.1f}'})
                print(f"{moves[-1]['from']} -> {moves[-1]['to']}: {moves[-1]['words']}  (+{best - base:.1f})")
    print(f'{len(moves)} moves')
    if a.dry_run:
        return
    keep = os.path.join(root, 'texte-vor-reparatur')
    if not os.path.isdir(keep):
        shutil.copytree(texts, keep)
    for s, ws in text.items():
        with open(os.path.join(texts, s + '.txt'), 'w', encoding='utf-8') as f:
            f.write(' '.join(ws) + '\n')
    with open(os.path.join(root, 'repairs.tsv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['from', 'to', 'words', 'gain'], delimiter='\t')
        w.writeheader()
        w.writerows(moves)


if __name__ == '__main__':
    main()
