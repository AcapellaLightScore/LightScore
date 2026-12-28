"""Turns sung songs and their lyrics into a DiffSinger dataset: each song aligned phone by phone,
cut at its pauses into segments of 5-15 s, every segment labelled with phones (SP for silence, AP for
breaths), word groups, and the notes sung (read from the voice: pitch per syllable, slurs where the
pitch moves within one).

  python prepare.py RECORDINGS_DIR OUT_DIR [--voice bass] [--cache CACHE] [--only NAME]

RECORDINGS_DIR holds the audio (any folders; a folder named de/ or en/ is the language's hint) and
texte/ (or lyrics/) with one text file per song, named like it. Out: wavs/, transcriptions.csv,
review.csv (segments worth a look), labels/ (Audacity label tracks per song), coverage.md.
"""
import argparse, csv, json, math, os, re, sys
from collections import Counter
import numpy as np
import soundfile as sf
import torch, torchaudio

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from align import Aligner, Span, STRIDE  # noqa: E402
from g2p import G2P, fetch_german_dict, words_of  # noqa: E402
from phones import is_vowel  # noqa: E402

RATE = 44100
FRAME = 0.01
AUDIO = ('.wav', '.aif', '.aiff', '.flac')
NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']


def note_name(midi: int, cents: int = 0) -> str:
    return f'{NAMES[midi % 12]}{midi // 12 - 1}' + (f'{cents:+d}' if cents else '')


def midi_of(name: str) -> int:
    m = re.match(r'([A-G]#?)(-?\d+)(?:[+-]\d+)?$', name)
    return NAMES.index(m.group(1)) + 12 * (int(m.group(2)) + 1) if m else -1


def load(path: str) -> np.ndarray:
    x, sr = sf.read(path, dtype='float32', always_2d=True)
    e = np.sqrt((x ** 2).mean(axis=0))
    x = x[:, int(np.argmax(e))] if x.shape[1] > 1 and e.min() < 0.05 * e.max() else x.mean(axis=1)
    x = x - x.mean()
    if sr != RATE:
        x = torchaudio.functional.resample(torch.from_numpy(x), sr, RATE).numpy()
    return x


def levels(x: np.ndarray) -> np.ndarray:
    n = int(FRAME * RATE)
    m = len(x) // n
    return 20 * np.log10(np.sqrt((x[: m * n].reshape(m, n) ** 2).mean(axis=1)) + 1e-9)


def pitch(x: np.ndarray) -> np.ndarray:
    """MIDI pitch per 10 ms frame (NaN where unvoiced), Praat's autocorrelation."""
    import parselmouth
    snd = parselmouth.Sound(x.astype(np.float64), RATE)
    p = snd.to_pitch_ac(time_step=FRAME, pitch_floor=50, pitch_ceiling=1100, voicing_threshold=0.45)
    hz = p.selected_array['frequency']
    t0 = p.xs()[0]
    midi = np.where(hz > 0, 69 + 12 * np.log2(np.maximum(hz, 1) / 440), np.nan)
    # Align to frame 0 = time 0.
    pad = int(round(t0 / FRAME))
    midi = np.concatenate([np.full(pad, np.nan), midi])
    # Averaged over 170 ms (about one vibrato cycle), so the vibrato's swing does not read as notes.
    voiced = ~np.isnan(midi)
    k = np.ones(17)
    num = np.convolve(np.where(voiced, midi, 0.0), k, mode='same')
    den = np.convolve(voiced.astype(float), k, mode='same')
    return np.where(voiced, num / np.maximum(den, 1), np.nan)


def find_lyrics(audio: str, root: str) -> str | None:
    stem = os.path.splitext(os.path.basename(audio))[0].lower()
    for d in ('texte', 'lyrics', 'text', 'texts'):
        folder = os.path.join(root, d)
        if os.path.isdir(folder):
            for f in os.listdir(folder):
                if os.path.splitext(f)[0].lower() == stem:
                    return os.path.join(folder, f)
    side = os.path.splitext(audio)[0] + '.txt'
    return side if os.path.exists(side) else None


def lyric_lines(text: str) -> list[str]:
    lines = []
    for line in text.splitlines():
        line = re.sub(r'\[[^\]]*\]', ' ', line).strip()     # [Refrain], [Strophe 2]: section marks
        if words_of(line):
            lines.append(line)
    return lines


def song_words(lines, g2p: G2P, hint: str):
    words = []
    for li, line in enumerate(lines):
        ws = words_of(line)
        lang = g2p.language(ws, hint)
        for w in ws:
            phones, tokens, src = g2p.word(w, lang)
            if phones:
                words.append({'word': w, 'lang': lang, 'phones': phones, 'tokens': tokens, 'source': src, 'line': li})
    return words


def groups_of(seq: list[tuple[str, str]]) -> list[int]:
    """DiffSinger's word division: a group starts at each vowel (and at SP/AP); consonants join the group before."""
    sizes: list[int] = []
    rest = ('SP', 'AP')
    for i, (lang, ph) in enumerate(seq):
        # A hum (m or n alone between rests) carries its note like a vowel.
        hum = ph in ('m', 'n') and (i == 0 or seq[i - 1][1] in rest) and (i + 1 == len(seq) or seq[i + 1][1] in rest)
        if ph in rest or is_vowel(lang, ph) or hum or not sizes:
            sizes.append(1)
        else:
            sizes[-1] += 1
    return sizes


def notes_for(t0: float, t1: float, midi: np.ndarray) -> list[tuple[str, float, int]]:
    """The notes sung between t0 and t1: one per stable pitch (slurs after the first)."""
    a, b = int(t0 / FRAME), max(int(t0 / FRAME) + 1, int(t1 / FRAME))
    seg = midi[a:b]
    voiced = ~np.isnan(seg)
    if voiced.sum() < 3:
        return [('rest', t1 - t0, 0)]
    # Notes are found on the pitch with the take's own tuning taken out (the singer's reference need not
    # be A = 440 Hz), rounded with hysteresis: a voice between two semitones, or with vibrato, keeps its
    # note until it moves more than 0.7 semitones away from it (plain rounding flickers D#2 E2 D#2 E2).
    # Gaps keep the last note; runs shorter than 80 ms are merged into their neighbours below.
    smooth = np.where(voiced, seg, np.nan)
    dev = 2 * np.pi * (smooth[voiced] - np.round(smooth[voiced]))
    tuning = float(np.angle(np.mean(np.exp(1j * dev))) / (2 * np.pi))
    rel = smooth - tuning
    cur = float(np.round(np.median(rel[voiced][:5])))
    vals = np.empty(len(rel))
    for i, v in enumerate(rel):
        if not np.isnan(v) and abs(v - cur) > 0.7:
            cur = float(np.round(v))
        vals[i] = cur
    runs = []
    for v in vals:
        if runs and runs[-1][0] == v:
            runs[-1][1] += 1
        else:
            runs.append([v, 1])
    merged = []
    for v, n in runs:
        if merged and (n * FRAME < 0.08 or merged[-1][0] == v):
            merged[-1][1] += n
        else:
            merged.append([v, n])
    if len(merged) > 1 and merged[0][1] * FRAME < 0.08:
        merged[1][1] += merged[0][1]
        merged.pop(0)
    total = sum(n for _, n in merged)
    out, k = [], 0
    for i, (v, n) in enumerate(merged):
        # Each note is labelled where it was really sung, in cents (DiffSinger reads "E2+23"): the
        # pitch model then learns the movement around the note, not the singer's intonation.
        here = smooth[k:k + n]
        k += n
        here = here[~np.isnan(here)]
        sung = float(np.median(here)) if len(here) else v + tuning
        semi = int(np.round(sung))
        out.append((note_name(semi, round(100 * (sung - semi))), (t1 - t0) * n / total, 1 if i else 0))
    return out


# Voiceless consonants (German MFA and ARPAbet), allowed to sound on after the last voiced frame.
VOICELESS = {'p', 't', 'k', 'f', 's', 'ʃ', 'ç', 'x', 'ts', 'pf', 'tʃ', 'h', 'sh', 'ch', 'th', 'hh', 'pʰ', 'tʰ', 'kʰ'}


def train_name(lang: str, ph: str) -> str:
    """A phone's training symbol. English unstressed AH is a schwa of its own (en/ax): with the stress
    digit dropped it merged with stressed AH, and the voice sang a full "ah" for every schwa."""
    if not lang:
        return ph
    if lang == 'en' and ph.lower() == 'ah0':
        return 'en/ax'
    return f'{lang}/{ph.rstrip("012")}'


def is_breath(lv: np.ndarray, midi: np.ndarray, floor: float, t0: float, t1: float) -> bool:
    """Noise well above the room but without pitch between t0 and t1: a breath."""
    a, b = int(t0 / FRAME), int(t1 / FRAME)
    return b - a > 10 and float(np.mean(lv[a:b] > floor + 12)) > 0.4 and float(np.mean(np.isnan(midi[a:b]))) > 0.7


def prepare_song(audio_path, lyrics_path, hint, al: Aligner, g2p: G2P, voice: str, out: str, stats: dict):
    name = re.sub(r'[^a-zA-Z0-9_-]+', '-', os.path.splitext(os.path.basename(audio_path))[0]).strip('-').lower()
    x = load(audio_path)
    lines = lyric_lines(open(lyrics_path, encoding='utf-8').read())
    words = song_words(lines, g2p, hint)
    if not words:
        return [], [{'segment': name, 'reason': 'no lyrics'}]
    phones = [p for w in words for p in w['phones']]
    tokens = [t for w in words for t in w['tokens']]
    lv = levels(x)
    floor = float(np.percentile(lv, 5))
    loud = float(np.percentile(lv, 95))
    gate = max(floor + 10, loud - 35)
    if all(w['word'] in ('mm', 'nn') for w in words):
        # A hum: the recogniser hears no phones in it, so the sound itself is the one long m (or n):
        # from the first to the last voiced frame (a hum can fill the take, so the level gate cannot tell).
        above = np.flatnonzero(~np.isnan(pitch(x)))
        if not len(above):
            return [], [{'segment': name, 'reason': 'hum too quiet'}]
        words = words[:1]
        spans = [Span(words[0]['phones'][0], above[0] * FRAME, (above[-1] + 1) * FRAME, 0.0)]
    else:
        em = al.emissions(x, RATE)
        spans = al.align(em, phones, tokens)
    midi = pitch(x)
    # Phones back onto their words; the end of a word's sound before a pause.
    k = 0
    for w in words:
        w['spans'] = spans[k:k + len(w['phones'])]
        k += len(w['phones'])
        w['start'] = w['spans'][0].start
        w['score'] = float(np.mean([s.score for s in w['spans']]))
    for i, w in enumerate(words):
        last = w['spans'][-1]
        a, b = int(last.start / FRAME), int(last.end / FRAME)
        above = np.flatnonzero(lv[a:b] > gate)
        w['end'] = min(last.end, (a + above[-1] + 1) * FRAME) if len(above) else last.start + 0.05
        # A breath after the word is loud enough to pass the gate, so the level alone would add it to
        # the word and there would never be a pause for it to be found in. The word's sound ends soon
        # after its last voiced frame: 50 ms after it, or 150 ms for a voiceless final consonant (t, s).
        a0 = int(w['start'] / FRAME)
        voiced = np.flatnonzero(~np.isnan(midi[a0:int(w['end'] / FRAME)]))
        if len(voiced):
            tail = 0.15 if last.phone.rstrip('012').lower() in VOICELESS else 0.05
            w['end'] = min(w['end'], (a0 + voiced[-1] + 1) * FRAME + tail)
        nxt = words[i + 1]['start'] if i + 1 < len(words) else len(x) / RATE
        w['gap'] = max(0.0, nxt - w['end'])
    # Audacity labels: the words, for checking by ear.
    os.makedirs(os.path.join(out, 'labels'), exist_ok=True)
    with open(os.path.join(out, 'labels', name + '.txt'), 'w') as f:
        for w in words:
            f.write(f"{w['start']:.3f}\t{w['end']:.3f}\t{w['word']}\n")
    # Segments: cut in pauses of 0.3 s and more, aiming at 5-15 s.
    segs, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        length = w['end'] - words[cur[0]]['start']
        # A long pause (over a second) always ends a segment: silence teaches the model nothing. A pause
        # with a breath in it ends one only past 10 s: the model must also learn breaths after singing
        # (cut there, every breath became a segment's first sound, and the model sang "ah" for them).
        breath_gap = i + 1 < len(words) and 0.3 <= w['gap'] < 1.0 and is_breath(
            lv, midi, floor, max(w['end'], words[i + 1]['start'] - 0.6), words[i + 1]['start'])
        pause_cut = w['gap'] >= 0.3 and (not breath_gap or length >= 10)
        if (length >= 5 and pause_cut) or (length >= 2 and w['gap'] >= 1.0) or length >= 15 or i == len(words) - 1:
            segs.append(cur)
            cur = []
    rows, review = [], []
    seg_no = 0
    for idx in segs:
        if len(idx) == 0:
            continue
        first, last = words[idx[0]], words[idx[-1]]
        prev_end = words[idx[0] - 1]['end'] if idx[0] > 0 else 0.0
        t0 = max(prev_end + 0.5 * (first['start'] - prev_end), first['start'] - 0.25)
        # The breath before a phrase usually sits in the pause the cut was made in: if there is one in
        # the 0.6 s before the first word, the segment starts with it (AP).
        lead = max(prev_end + 0.05, first['start'] - 0.6, 0.0)
        lead_breath = first['start'] - lead > 0.15 and is_breath(lv, midi, floor, lead, first['start'])
        if lead_breath:
            t0 = min(t0, max(0.0, lead - 0.05))
        t1 = min(last['end'] + 0.25, last['end'] + 0.5 * last['gap'])
        if t1 - t0 < 1.0:
            continue
        seq: list[tuple[str, str]] = []
        durs: list[float] = []
        cursor = t0
        if lead_breath:
            if lead - t0 > 0.01:
                seq.append(('', 'SP'))
                durs.append(lead - t0)
            seq.append(('', 'AP'))
            durs.append(first['start'] - max(t0, lead))
            cursor = first['start']
        elif first['start'] - t0 > 0.01:
            seq.append(('', 'SP'))
            durs.append(first['start'] - t0)
            cursor = first['start']
        for j in idx:
            w = words[j]
            for s, ph in zip(w['spans'], w['phones']):
                end = s.end if s is not w['spans'][-1] else w['end']
                seq.append((w['lang'], ph))
                durs.append(max(0.01, end - cursor))
                cursor = end
            if j != idx[-1] and w['gap'] >= 0.12:
                gap_end = words[j + 1]['start']
                # A breath: noise in the last part of the pause, before the next phrase.
                breath = is_breath(lv, midi, floor, max(cursor, gap_end - 0.6), gap_end)
                if breath and gap_end - cursor > 0.25:
                    split = gap_end - min(0.6, (gap_end - cursor) * 0.6)
                    seq.append(('', 'SP'))
                    durs.append(split - cursor)
                    seq.append(('', 'AP'))
                    durs.append(gap_end - split)
                else:
                    seq.append(('', 'SP'))
                    durs.append(gap_end - cursor)
                cursor = gap_end
        if t1 - cursor > 0.01:
            seq.append(('', 'SP'))
            durs.append(t1 - cursor)
        sizes = groups_of(seq)
        notes, k, t = [], 0, t0
        for n in sizes:
            g_dur = sum(durs[k:k + n])
            if seq[k][1] in ('SP', 'AP'):
                notes.append(('rest', g_dur, 0))
            else:
                notes += notes_for(t, t + g_dur, midi)
            k += n
            t += g_dur
        assert sum(sizes) == len(seq) and abs(sum(durs) - sum(d for _, d, _ in notes)) < 1e-3, seg_no
        seg_name = f'{voice}_{name}_{seg_no:03d}'
        seg_no += 1
        os.makedirs(os.path.join(out, 'wavs'), exist_ok=True)
        sf.write(os.path.join(out, 'wavs', seg_name + '.wav'), x[int(t0 * RATE): int(t1 * RATE)], RATE, subtype='PCM_16')
        ph_seq = [train_name(lang, ph) for lang, ph in seq]
        rows.append({'name': seg_name, 'ph_seq': ' '.join(ph_seq), 'ph_dur': ' '.join(f'{d:.4f}' for d in durs),
                     'ph_num': ' '.join(map(str, sizes)), 'note_seq': ' '.join(n for n, _, _ in notes),
                     'note_dur': ' '.join(f'{d:.4f}' for _, d, _ in notes), 'note_slur': ' '.join(str(s) for _, _, s in notes)})
        # Worth a look: unsure placement, words from the fallback reader, crushed phones, very long pieces.
        reasons = []
        worst = min(words[j]['score'] for j in idx)
        if worst < -3.0:
            reasons.append(f'alignment unsure ({worst:.1f})')
        odd = [words[j]['word'] for j in idx if words[j]['source'].startswith('espeak') or 'check' in words[j]['source']]
        if odd:
            reasons.append('words to check: ' + ', '.join(sorted(set(odd))))
        short = sum(1 for d, (_, ph) in zip(durs, seq) if ph not in ('SP', 'AP') and d < 0.025)
        if short > 2:
            reasons.append(f'{short} phones under 25 ms')
        if t1 - t0 > 16:
            reasons.append(f'long ({t1 - t0:.1f} s)')
        if reasons:
            review.append({'segment': seg_name, 'start': f'{t0:.2f}', 'end': f'{t1:.2f}', 'reason': '; '.join(reasons),
                           'text': ' '.join(words[j]['word'] for j in idx)})
        for (lang, ph), d in zip(seq, durs):
            stats['phones'][train_name(lang, ph)] += 1
        for nm, d, _ in notes:
            if nm != 'rest':
                stats['notes'][re.sub(r'[+-]\d+$', '', nm)] += d
        stats['seconds'] += t1 - t0
    return rows, review


def coverage(stats: dict, rows: list) -> str:
    lines = [f"# Coverage\n\n{len(rows)} segments, {stats['seconds'] / 60:.1f} min.\n", '## Phones (count; under 20 is thin)\n']
    for lang in ('de', 'en'):
        items = sorted(((p, n) for p, n in stats['phones'].items() if p.startswith(lang + '/')), key=lambda t: t[1])
        lines.append(f"**{lang}:** " + ', '.join(f"{p.split('/')[1]} {n}" + (' ⚠' if n < 20 else '') for p, n in items) + '\n')
    lines.append('## Notes sung (seconds per pitch)\n')
    for nm in sorted(stats['notes'], key=midi_of):
        lines.append(f"- {nm}: {stats['notes'][nm]:.1f} s")
    return '\n'.join(lines) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('recordings')
    ap.add_argument('out')
    ap.add_argument('--voice', default='bass')
    ap.add_argument('--cache', default=os.path.expanduser('~/.cache/lightscore-voice'))
    ap.add_argument('--only')
    a = ap.parse_args()
    g2p = G2P(fetch_german_dict(a.cache))
    al = Aligner(threads=int(os.environ.get('OMP_NUM_THREADS') or os.cpu_count()))     # several at once: give each its share
    files = sorted(os.path.join(r, f) for r, _, fs in os.walk(a.recordings) for f in fs if f.lower().endswith(AUDIO))
    stats = {'phones': Counter(), 'notes': Counter(), 'seconds': 0.0}
    all_rows, all_review, missing = [], [], []
    os.makedirs(a.out, exist_ok=True)
    for path in files:
        if a.only and a.only.lower() not in path.lower():
            continue
        lyr = find_lyrics(path, a.recordings)
        if not lyr:
            missing.append(os.path.relpath(path, a.recordings))
            continue
        parts = os.path.relpath(path, a.recordings).lower().split(os.sep)
        hint = 'en' if 'en' in parts else 'de'
        rows, review = prepare_song(path, lyr, hint, al, g2p, a.voice, a.out, stats)
        print(f'{os.path.basename(path)}: {len(rows)} segments, {len(review)} to review', flush=True)
        all_rows += rows
        all_review += review
    cols = ['name', 'ph_seq', 'ph_dur', 'ph_num', 'note_seq', 'note_dur', 'note_slur']
    with open(os.path.join(a.out, 'transcriptions.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(all_rows)
    with open(os.path.join(a.out, 'review.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['segment', 'start', 'end', 'reason', 'text'])
        w.writeheader()
        w.writerows(all_review)
    with open(os.path.join(a.out, 'coverage.md'), 'w') as f:
        f.write(coverage(stats, all_rows) + (f"\nNo lyrics found for: {', '.join(missing)}\n" if missing else ''))
    print(json.dumps({'segments': len(all_rows), 'minutes': round(stats['seconds'] / 60, 1), 'review': len(all_review), 'missing_lyrics': missing}))


if __name__ == '__main__':
    main()
