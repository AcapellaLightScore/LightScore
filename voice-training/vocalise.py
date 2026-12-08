"""Bass lines and scat syllables (du, dum, bam, di, mmm …) as training takes: no transcript knows how
many syllables were sung, but the phone recogniser hears them. Each stretch is cut at its pauses, the
recogniser's own reading (free decoding, no text given) is turned into syllables, and those are
written as the take's lyrics in the layout prepare.py reads (de/NN-name-PP.wav, texte/NN-name-PP.txt).

  python vocalise.py SESSION.wav VOCALISES.tsv RECORDINGS_DIR [--first-number 90]

VOCALISES.tsv, one stretch per line (tab-separated, '#' starts a comment):  start  end  name  [all]
With 'all' every take of the stretch is kept as heard, also where it reads like words: for improvised
bass parts that mix syllables with bits of lyrics.
Only takes that read as syllables (few kinds, repeated: bam ba bam, di bi di) are kept; a take that
reads like words (singing with lyrics the transcript missed) is skipped and listed, with its reading,
so it can be given its text in SONGS.tsv instead.
"""
import argparse, csv, os, re, sys
import numpy as np
import soundfile as sf
import torch, torchaudio

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from align import Aligner, RATE as ALIGN_RATE, STRIDE  # noqa: E402

FRAME = 0.01
# Recogniser tokens -> how the syllable is written (German spelling, read back by g2p's vocable rule).
ONSET = {'d': 'd', 't': 't', 'b': 'b', 'p': 'b', 'l': 'l', 'm': 'm', 'n': 'n', 'v': 'w', 'w': 'w', 'h': 'h', 'ɡ': 'g', 'k': 'g', 'ʃ': 'sch', 's': 's', 'z': 's', 'f': 'f', 'ʒ': 'sch', 'dʒ': 'dsch', 'tʃ': 'tsch', 'j': 'j'}
VOWEL = {'u': 'u', 'uː': 'u', 'ʊ': 'u', 'o': 'o', 'oː': 'o', 'ɔ': 'o', 'ɔː': 'o', 'oʊ': 'o', 'a': 'a', 'aː': 'a', 'ʌ': 'a', 'ɐ': 'a', 'ɑ': 'a', 'ɑː': 'a',
         'æ': 'ä', 'i': 'i', 'iː': 'i', 'ɪ': 'i', 'e': 'e', 'eː': 'e', 'ɛ': 'e', 'ɛː': 'e', 'ə': 'e', 'y': 'ü', 'yː': 'ü', 'ʏ': 'ü', 'ø': 'ö', 'øː': 'ö',
         'aɪ': 'ai', 'aʊ': 'au', 'eɪ': 'e', 'ɔø': 'eu', 'ɔɪ': 'eu'}
CODA = {'m': 'm', 'n': 'n', 'ŋ': 'ng', 'l': 'l'}
# What a syllable singer sings: one soft attack (or none), a vowel, perhaps a nasal; or a hum.
SCAT_SYLLABLE = re.compile(r'^(?:[bdtgklmnhjw]?(?:[aeiouäöü]|au|ai)(?:m|n|ng)?|mm|nn)$')


def levels(x: np.ndarray, sr: int) -> np.ndarray:
    n = int(FRAME * sr)
    m = len(x) // n
    return 20 * np.log10(np.sqrt((x[: m * n].reshape(m, n) ** 2).mean(axis=1)) + 1e-9)


def takes_in(lv: np.ndarray, gate: float, a: float, b: float, longest: float = 20.0) -> list[tuple[float, float]]:
    """Sung stretches between a and b, cut at pauses (0.3 s quiet); a stretch over `longest` seconds is
    cut again at its quietest moment."""
    seg = lv[int(a / FRAME): int(b / FRAME)] > gate
    runs, start, quiet, end = [], None, 0, 0
    for i, v in enumerate(seg):
        if v:
            start = i if start is None else start
            quiet, end = 0, i
        else:
            quiet += 1
            if start is not None and quiet >= 30:
                runs.append((start, end + 1))
                start = None
    if start is not None:
        runs.append((start, end + 1))
    out = []
    while runs:
        s, e = runs.pop(0)
        if (e - s) * FRAME > longest:
            lo, hi = s + int(5 / FRAME), e - int(5 / FRAME)
            window = lv[int(a / FRAME) + lo: int(a / FRAME) + hi]
            cut = lo + int(np.argmin(np.convolve(window, np.ones(5) / 5, mode='same')))
            runs[:0] = [(s, cut), (cut, e)]
            continue
        if (e - s) * FRAME >= 1.0:
            out.append((a + s * FRAME, a + e * FRAME))
    # Join neighbours that are close and short together, so takes are 3-20 s where possible.
    joined = []
    for t in out:
        if joined and t[0] - joined[-1][1] < 1.0 and t[1] - joined[-1][0] <= 12:
            joined[-1] = (joined[-1][0], t[1])
        else:
            joined.append(t)
    return joined


def syllables(tokens: list[str]) -> list[str]:
    """Recogniser tokens (in order) as written syllables: onset consonant(s), vowel, nasal coda.
    An m or n before a vowel opens the next syllable; one with no vowel near it is hummed (mm)."""
    out, onset, i = [], '', 0
    while i < len(tokens):
        t = tokens[i]
        if t in VOWEL:
            syl = (onset or '') + VOWEL[t]
            onset = ''
            nxt = tokens[i + 1] if i + 1 < len(tokens) else None
            after = tokens[i + 2] if i + 2 < len(tokens) else None
            if nxt in CODA and (after is None or after not in VOWEL):
                syl += CODA[nxt]
                i += 1
            out.append(syl)
        elif t in ('m', 'n') and (i + 1 >= len(tokens) or tokens[i + 1] not in VOWEL) and not onset:
            out.append('mm' if t == 'm' else 'nn')
        elif t in ONSET:
            onset = ONSET[t] if not onset else onset   # a second consonant (t d) is the same attack heard twice
        i += 1
    # The same vowel heard twice in a row without a new attack is one held syllable.
    merged = []
    for s in out:
        if merged and re.fullmatch(r'[aeiouäöü]+', s) and merged[-1].endswith(s):
            continue
        merged.append(s)
    return merged


def voiced_share(x: np.ndarray, sr: int) -> float:
    import parselmouth
    p = parselmouth.Sound(x.astype(np.float64), sr).to_pitch_ac(time_step=FRAME, pitch_floor=50, pitch_ceiling=1100)
    return float(np.mean(p.selected_array['frequency'] > 0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('session')
    ap.add_argument('vocalises')
    ap.add_argument('out')
    ap.add_argument('--first-number', type=int, default=90)
    a = ap.parse_args()
    info = sf.info(a.session)
    sr = info.samplerate
    x, _ = sf.read(a.session, dtype='float32', always_2d=True)
    x = x.mean(axis=1)
    lv = levels(x, sr)
    gate = max(float(np.percentile(lv, 5)) + 10, float(np.percentile(lv, 95)) - 35)
    al = Aligner(threads=os.cpu_count())
    inv = {v: k for k, v in al.vocab.items()}
    rows = [l.split('#', 1)[0].rstrip('\n').split('\t') for l in open(a.vocalises, encoding='utf-8')]
    rows = [[c.strip() for c in r] for r in rows if len(r) >= 3 and r[0].strip()]
    os.makedirs(os.path.join(a.out, 'de'), exist_ok=True)
    os.makedirs(os.path.join(a.out, 'texte'), exist_ok=True)
    index, skipped = [], []
    for no, row in enumerate(rows, a.first_number):
        start, end, name = row[:3]
        keep_all = len(row) > 3 and row[3] == 'all'
        for p, (t0, t1) in enumerate(takes_in(lv, gate, float(start), float(end)), 1):
            t0, t1 = max(0.0, t0 - 0.15), t1 + 0.15
            clip = x[int(t0 * sr): int(t1 * sr)]
            y = torchaudio.functional.resample(torch.from_numpy(clip), sr, ALIGN_RATE).numpy()
            em = al.emissions(y, ALIGN_RATE)
            ids = em.argmax(dim=1).tolist()
            toks, prev = [], None
            for i in ids:
                if i != prev and i != al.blank:
                    toks.append(inv[i])
                prev = i
            stem = f'{no:02d}-{name}-{p:02d}'
            syl = syllables(toks)
            if not syl and voiced_share(clip, sr) > 0.5:
                syl = ['mm']          # the recogniser hears nothing in a hum, but the pitch is there
            if not syl:
                skipped.append(f'{stem} {t0:.1f}-{t1:.1f}: nothing heard')
                continue
            scat = sum(1 for s in syl if SCAT_SYLLABLE.match(s)) / len(syl)
            kinds = len(set(syl)) / len(syl)
            rate = len(syl) / (t1 - t0)
            # Few syllables over a long stretch: the recogniser missed most of it (or it was hummed in part).
            if not keep_all and (scat < 0.9 or (kinds > 0.6 and len(syl) > 6) or (syl != ['mm'] and rate < 0.6)):
                skipped.append(f'{stem} {t0:.1f}-{t1:.1f}: ' + ' '.join(syl[:30]))
                continue
            sf.write(os.path.join(a.out, 'de', stem + '.wav'), clip, sr, subtype=info.subtype if info.subtype in ('PCM_16', 'PCM_24') else 'PCM_24')
            # Lines of up to eight syllables keep the lyrics readable; prepare.py ignores line breaks.
            lines = [' '.join(syl[i:i + 8]) for i in range(0, len(syl), 8)]
            with open(os.path.join(a.out, 'texte', stem + '.txt'), 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines) + '\n')
            index.append({'take': stem, 'lang': 'de', 'start': f'{t0:.2f}', 'end': f'{t1:.2f}', 'seconds': f'{t1 - t0:.1f}', 'text': ' '.join(syl)})
    path = os.path.join(a.out, 'vocalise-takes.tsv')
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['take', 'lang', 'start', 'end', 'seconds', 'text'], delimiter='\t')
        w.writeheader()
        w.writerows(index)
    print(f'{len(index)} takes, {sum(float(r["seconds"]) for r in index) / 60:.1f} min; {len(skipped)} skipped (words, not syllables?)')
    for s in skipped:
        print('-', s)


if __name__ == '__main__':
    main()
