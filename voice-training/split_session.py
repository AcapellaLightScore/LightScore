"""Splits one long session recording (many songs sung in a row, German and English mixed) into the
layout prepare.py reads: one audio file and one lyrics file per take, sorted into de/ and en/.

  python split_session.py SESSION.wav TRANSCRIPT.json SONGS.tsv OUT_DIR [--fixes FIXES.tsv]

TRANSCRIPT.json is a speech-to-text result with times per word (ElevenLabs Scribe: segments[].words[]
with text, start_time, end_time). It only places the songs and supplies the words as sung; the phone
alignment later works on the audio itself.

SONGS.tsv, one song per line (tab-separated, '#' starts a comment):
  start  end  lang  name  [TEXT[:FIRST-LAST]]
Times in seconds of the session; a song holds the words that start inside [start, end). Parts of the
session that are not listed (warm-ups, vocalises, passages the transcript got wrong) are left out.
With TEXT (a lyrics file, found next to SONGS.tsv, in --texts or as given; optionally only lines
FIRST-LAST, '#' lines not counted) the transcript is not used: the whole stretch becomes one take with
that text, for passages the transcript missed. Syllable marks (Eve-ning) and breath marks (|) are dropped.

FIXES.tsv (optional): corrections of the transcript, applied per song before the lines are written:
  song  wrong  right          (song '*' for every song; plain text, whole-word match)

Each song is cut into takes at real pauses (quiet for at least --pause seconds) and wherever the
transcript marks singing without words ([singt], [singing]); a long wordless stretch never ends up in
a take. Out: de/ and en/ with NN-song-PP.wav, texte/NN-song-PP.txt (one sentence per line),
takes.tsv (where each take sits in the session) and session-labels.txt (an Audacity label track for
the whole session, to check the cuts by ear).
"""
import argparse, csv, json, os, re
import numpy as np
import soundfile as sf

FRAME = 0.01
TAG = re.compile(r'^\[[^\]]*\]$')
# The transcript sometimes stacks dozens of words on one instant (it lost track and repeated itself);
# stacks this big are dropped. Small stacks are real words with squeezed times and stay.
STACK = 30


# Breath marks some transcripts write ([atmet], [atmet tief], [breath]): with --keep-breaths they do not
# end a take, so phrases keep their breaths inside (prepare.py labels them AP).
BREATH = re.compile(r'^\[(atmet|atmet aus|atmet tief|breath|inhales?|breathes( in)?)\]$', re.I)


def words_of(transcript: dict, keep_breaths: bool = False) -> list[dict]:
    """All words in order, each with start, end, text and `brk` (singing without words just before it)."""
    raw = [w for s in transcript['segments'] for w in s['words'] if w['text'].strip()]
    out, i, brk = [], 0, False
    while i < len(raw):
        j = i
        while j + 1 < len(raw) and abs(raw[j + 1]['start_time'] - raw[i]['start_time']) < 0.01:
            j += 1
        group = raw[i:j + 1]
        i = j + 1
        if len(group) >= STACK:
            brk = True
            continue
        for w in group:
            t = w['text'].strip()
            if TAG.match(t):
                brk = brk or not (keep_breaths and BREATH.match(t))
                continue
            out.append({'text': t, 'start': float(w['start_time']), 'end': float(w['end_time']), 'brk': brk})
            brk = False
    return out


def read_tsv(path: str) -> list[list[str]]:
    rows = []
    for line in open(path, encoding='utf-8'):
        line = line.split('#', 1)[0].rstrip('\n')
        if line.strip():
            rows.append([c.strip() for c in line.split('\t')])
    return rows


def levels(x: np.ndarray, sr: int) -> np.ndarray:
    n = int(FRAME * sr)
    m = len(x) // n
    return 20 * np.log10(np.sqrt((x[: m * n].reshape(m, n) ** 2).mean(axis=1)) + 1e-9)


def sound_end(lv: np.ndarray, gate: float, t: float, limit: float) -> float:
    """Where the sound that is on at t really ends: transcripts end held notes early. Follows the level
    while it stays above the gate (dips under 150 ms are bridged), never past `limit`."""
    a, b = int(t / FRAME), int(limit / FRAME)
    quiet = 0
    for k in range(a, min(b, len(lv))):
        quiet = quiet + 1 if lv[k] < gate else 0
        if quiet >= 15:
            return max(t, (k - quiet + 1) * FRAME)
    return max(t, limit)


def quiet_share(lv: np.ndarray, gate: float, t0: float, t1: float) -> float:
    a, b = int(t0 / FRAME), int(t1 / FRAME)
    return float(np.mean(lv[a:b] < gate)) if b > a else 0.0


def apply_fixes(text: str, fixes: list[tuple[str, str]]) -> str:
    for wrong, right in fixes:
        text = re.sub(r'(?<![\w\'])' + re.escape(wrong) + r'(?![\w\'])', right, text)
    return text


def lines_of(text: str) -> list[str]:
    text = re.sub(r'["„“”«»]', '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    parts = re.split(r'(?<=[.?!])\s+', text)
    return [p.strip() for p in parts if re.search(r'[A-Za-zÄÖÜäöüß]', p)]


def given_text(spec: str, folders: list[str]) -> list[str]:
    m = re.match(r'^(.*?)(?::(\d+)-(\d+))?$', spec)
    name, first, last = m.group(1), m.group(2), m.group(3)
    path = next((os.path.join(d, name) for d in folders if d and os.path.exists(os.path.join(d, name))), name)
    lines = [l.strip() for l in open(path, encoding='utf-8') if l.strip() and not l.lstrip().startswith('#')]
    if first:
        lines = lines[int(first) - 1:int(last)]
    lines = [re.sub(r'(?<=\w)-(?=\w)', '', l).replace('|', ' ') for l in lines]
    return [re.sub(r'\s+', ' ', l).strip() for l in lines]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('session')
    ap.add_argument('transcript')
    ap.add_argument('songs')
    ap.add_argument('out')
    ap.add_argument('--fixes')
    ap.add_argument('--texts', help='folder with lyrics files named in SONGS.tsv')
    ap.add_argument('--pause', type=float, default=0.6, help='quiet seconds that end a take')
    ap.add_argument('--wordless', type=float, default=2.5, help='seconds without words that end a take even if not quiet')
    ap.add_argument('--keep-breaths', action='store_true', help='breath marks in the transcript ([atmet]) do not end a take')
    ap.add_argument('--pad', type=float, default=0.6, help='sound kept before the first word (room for the breath)')
    a = ap.parse_args()

    words = words_of(json.load(open(a.transcript, encoding='utf-8')), a.keep_breaths)
    fixes = read_tsv(a.fixes) if a.fixes else []
    info = sf.info(a.session)
    sr = info.samplerate
    x, _ = sf.read(a.session, dtype='float32', always_2d=True)
    x = x.mean(axis=1)
    lv = levels(x, sr)
    floor, loud = float(np.percentile(lv, 5)), float(np.percentile(lv, 95))
    gate = max(floor + 10, loud - 35)
    total = len(x) / sr

    os.makedirs(os.path.join(a.out, 'texte'), exist_ok=True)
    index, labels, problems = [], [], []
    for no, row in enumerate(read_tsv(a.songs), 1):
        start, end, lang, name = float(row[0]), float(row[1]), row[2], row[3]
        if len(row) >= 5 and row[4]:
            lines = given_text(row[4], [os.path.dirname(os.path.abspath(a.songs)), a.texts or '', '.'])
            folder = os.path.join(a.out, lang)
            os.makedirs(folder, exist_ok=True)
            stem = f'{no:02d}-{name}-01'
            sf.write(os.path.join(folder, stem + '.wav'), x[int(start * sr): int(end * sr)], sr, subtype=info.subtype if info.subtype in ('PCM_16', 'PCM_24') else 'PCM_24')
            with open(os.path.join(a.out, 'texte', stem + '.txt'), 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines) + '\n')
            index.append({'take': stem, 'lang': lang, 'start': f'{start:.2f}', 'end': f'{end:.2f}', 'seconds': f'{end - start:.1f}', 'text': ' / '.join(lines)})
            labels.append(f'{start:.3f}\t{end:.3f}\t{stem}')
            continue
        ws = [w for w in words if start <= w['start'] < end]
        if not ws:
            problems.append(f'{name}: no words between {start} and {end}')
            continue
        own = [(f[1], f[2]) for f in fixes if len(f) >= 3 and f[0] in ('*', name)]
        # Takes: cut at quiet pauses, at wordless singing, and at long gaps without words.
        takes, cur = [], [ws[0]]
        for w, nxt in zip(ws, ws[1:] + [None]):
            # A held note may outlast the transcript's word end, but not by much: beyond that it is
            # more likely singing without words.
            limit = min(nxt['start'], w['end'] + 1.5) if nxt else min(total, w['end'] + 1.5)
            w['sound_end'] = sound_end(lv, gate, w['end'], limit)
            if nxt is None:
                break
            gap = nxt['start'] - w['sound_end']
            wordless = nxt['start'] - w['end']
            if nxt['brk'] or gap >= a.pause or (wordless >= a.wordless and quiet_share(lv, gate, w['end'], nxt['start']) < 0.5):
                takes.append(cur)
                cur = []
            cur.append(nxt)
        takes.append(cur)
        folder = os.path.join(a.out, lang)
        os.makedirs(folder, exist_ok=True)
        for p, take in enumerate(takes, 1):
            first, last = take[0], take[-1]
            i0 = words.index(first)
            prev_end = words[i0 - 1]['sound_end'] if i0 > 0 and 'sound_end' in words[i0 - 1] else max(0.0, first['start'] - 1)
            # A take after singing without words starts right at its first word.
            t0 = max(first['start'] - a.pad, (prev_end + first['start']) / 2) if not first['brk'] else first['start'] - 0.05
            t1 = min(last['sound_end'] + a.pad, total)
            i1 = words.index(last)
            if i1 + 1 < len(words):
                nxt = words[i1 + 1]
                t1 = min(t1, (last['sound_end'] + nxt['start']) / 2 if not nxt['brk'] else last['sound_end'] + 0.05)
            text = apply_fixes(' '.join(w['text'] for w in take), own)
            lines = lines_of(text)
            stem = f'{no:02d}-{name}-{p:02d}'
            if re.search(r'\d', text):
                problems.append(f'{stem}: digits left in "{text}" (write them out in the fixes)')
            sf.write(os.path.join(folder, stem + '.wav'), x[int(t0 * sr): int(t1 * sr)], sr, subtype=info.subtype if info.subtype in ('PCM_16', 'PCM_24') else 'PCM_24')
            with open(os.path.join(a.out, 'texte', stem + '.txt'), 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines) + '\n')
            index.append({'take': stem, 'lang': lang, 'start': f'{t0:.2f}', 'end': f'{t1:.2f}', 'seconds': f'{t1 - t0:.1f}', 'text': ' / '.join(lines)})
            labels.append(f'{t0:.3f}\t{t1:.3f}\t{stem}')
    with open(os.path.join(a.out, 'takes.tsv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['take', 'lang', 'start', 'end', 'seconds', 'text'], delimiter='\t')
        w.writeheader()
        w.writerows(index)
    with open(os.path.join(a.out, 'session-labels.txt'), 'w') as f:
        f.write('\n'.join(labels) + '\n')
    secs = sum(float(r['seconds']) for r in index)
    by_lang = {l: sum(float(r['seconds']) for r in index if r['lang'] == l) / 60 for l in sorted({r['lang'] for r in index})}
    print(f'{len(index)} takes, {secs / 60:.1f} min (' + ', '.join(f'{l} {m:.1f} min' for l, m in by_lang.items()) + ')')
    for p in problems:
        print('!', p)


if __name__ == '__main__':
    main()
