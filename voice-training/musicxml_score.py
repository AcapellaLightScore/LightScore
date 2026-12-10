"""One voice of a MusicXML score as a render.py score (lyrics, notes, beats).

  python musicxml_score.py SCORE.musicxml PART OUT.txt [--lang en] [--fix ot=of] [--octave 0] [--no-breaths]

PART is the part's id (P6) or its name (B). Tempo changes are folded into the lengths (all beats are
at the first tempo). Syllables become words (begin/middle/end), tied notes one
note, notes without a syllable a melisma on the syllable before. At the end of a sentence part (comma,
full stop) a breath is taken from the last note when no rest follows.
"""
import argparse, re
import xml.etree.ElementTree as ET

STEPS = 'CDEFGAB'
SCAT = re.compile(r'^[bdtgklmnhjw]?(?:[aeiouäöü]|au|ai|ei)+h*(?:m|n|ng)?$|^[bdtgkh][mn]$|^m+h*$')


def english_spelling(word: str) -> str:
    """Sung contractions as dictionary words: ev'ry -> every, pickin' -> picking, 'cause -> cause."""
    w = word.replace('’', "'")
    low = w.lower()
    if low.startswith("ev'ry"):
        w = w[:2] + 'e' + w[3:]
    if low.endswith("in'") and len(low) > 4:
        w = w[:-1] + 'g'
    return w.lstrip("'")


def known_words() -> set:
    """Words of both dictionaries (lower case), to tell a word from scat syllables."""
    import os, sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from g2p import G2P, fetch_german_dict
    g = G2P(fetch_german_dict(os.path.expanduser('~/.cache/lightscore-voice')))
    return set(g.de) | set(g.cmu)


def note_name(step: str, alter: int, octave: int) -> str:
    return step + {1: '#', -1: 'b', 0: ''}.get(alter, '') + str(octave)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('score')
    ap.add_argument('part')
    ap.add_argument('out')
    ap.add_argument('--lang', default='en')
    ap.add_argument('--fix', action='append', default=[], help='WRONG=RIGHT for a lyric word (typos in the score)')
    ap.add_argument('--octave', type=int, default=0, help='move the voice by octaves')
    ap.add_argument('--no-breaths', action='store_true')
    ap.add_argument('--breath', type=float, default=0.5, help='beats taken for a breath')
    ap.add_argument('--swing', type=float, default=0.5, help="where the off-beat eighth starts within the beat: 0.5 straight, 0.667 swing (2:1)")
    ap.add_argument('--tempo', type=float, help='quarter notes per minute, where the score has no tempo (or to change it)')
    a = ap.parse_args()
    fixes = dict(f.split('=', 1) for f in a.fix)
    root = ET.parse(a.score).getroot()
    names = {sp.get('id'): sp.findtext('part-name') for sp in root.iter('score-part')}
    part = next(p for p in root.iter('part') if p.get('id') == a.part or names.get(p.get('id')) == a.part)
    tempo = a.tempo or next((float(s.get('tempo')) for s in root.iter('sound') if s.get('tempo')), 80.0)
    first_tempo = tempo
    first_tempo_score = next((float(s.get('tempo')) for s in root.iter('sound') if s.get('tempo')), None)
    # Tempo marks usually stand in the top part only: the map is read from all parts, by measure.
    tempo_at = {}
    for p in root.iter('part'):
        for i, m in enumerate(p.findall('measure')):
            for snd in m.iter('sound'):
                if snd.get('tempo') and not (a.tempo and i == 0):
                    tempo_at.setdefault(i, float(snd.get('tempo')) * (a.tempo / first_tempo_score if a.tempo and first_tempo_score else 1))
    first_lyric = next((l.findtext('text') for l in part.iter('lyric') if l.findtext('text')), 'a')

    # Events: ('note', name, beats, syllable, syllabic, tie_stop) or ('rest', beats).
    events, divisions, pos = [], 1, 0.0

    # Beats with a triplet in them are swung already: they keep their written time.
    tuplet_beats, p0 = set(), 0.0
    for m in part.findall('measure'):
        d = m.find('attributes/divisions')
        dv = int(d.text) if d is not None else (dv if 'dv' in dir() else 1)
        for n in m.findall('note'):
            if n.find('chord') is not None or n.find('grace') is not None:
                continue
            w = int(n.findtext('duration')) / dv
            if n.find('time-modification') is not None:
                for b in range(int(p0 + 1e-6), int(p0 + w - 1e-6) + 1):
                    tuplet_beats.add(b)
            p0 += w

    def warp(x: float) -> float:
        """Swing: within each quarter beat the first half is stretched to `swing`, the second squeezed."""
        whole, frac = divmod(x, 1.0)
        if int(whole) in tuplet_beats:
            return x
        s = a.swing
        return whole + (frac * s / 0.5 if frac <= 0.5 else s + (frac - 0.5) * (1 - s) / 0.5)
    for mi, m in enumerate(part.findall('measure')):
        d = m.find('attributes/divisions')
        if d is not None:
            divisions = int(d.text)
        # A tempo mark in the measure counts from its start (good enough for choir scores).
        tempo = tempo_at.get(mi, tempo)
        for n in m.findall('note'):
            if n.find('chord') is not None or n.find('grace') is not None:
                continue
            # Lengths in quarter beats at the first tempo; a later tempo scales them.
            written = int(n.findtext('duration')) / divisions
            beats = (warp(pos + written) - warp(pos)) * first_tempo / tempo
            pos += written
            if n.find('rest') is not None:
                events.append(['rest', beats])
                continue
            p = n.find('pitch')
            name = note_name(p.findtext('step'), int(float(p.findtext('alter') or 0)), int(p.findtext('octave')) + a.octave)
            ly = n.find('lyric')
            text = ly.findtext('text') if ly is not None else None
            syllabic = ly.findtext('syllabic') if ly is not None else None
            tie_stop = any(t.get('type') == 'stop' for t in n.findall('tie'))
            if tie_stop and events and events[-1][0] == 'note' and text is None:
                events[-1][2] += beats          # tied: one longer note
                continue
            events.append(['note', name, beats, text, syllabic])

    # Words: a list of syllables, each a list of (note, beats); the word's text; punctuation after it.
    words, cur, last_syllable = [], None, None
    for e in events:
        if e[0] == 'rest':
            if words and words[-1][0] == 'rest':
                words[-1][1] += e[1]
            else:
                words.append(['rest', e[1]])
            cur = None
            continue
        _, name, beats, text, syllabic = e
        if text is None:
            # A melisma: the note belongs to the syllable before.
            if words and words[-1][0] == 'word':
                words[-1][1][-1].append((name, beats))
                continue
            # No syllable after a rest: choir scores mean the last one again (never drop the note,
            # or this voice falls out of time with the others).
            text, syllabic = (last_syllable or re.sub(r'[^\w\'’-]', '', first_lyric) or 'a'), 'single'
        clean = re.sub(r'[^\w\'’-]', '', text)
        last_syllable = clean or last_syllable
        punct = text[len(text.rstrip('.,;:!?')):]
        # A syllable cut at an apostrophe (Ev' | ry-bo-dy) is often marked single: it still begins the word.
        joined = False
        if syllabic in ('begin', 'middle', 'end') and cur is None and words and words[-1][0] == 'word' and words[-1][2].endswith(("'", '’')):
            cur, joined = words[-1], True
        if (syllabic in ('middle', 'end') or joined) and cur is not None:
            cur[1].append([(name, beats)])
            cur[2] += clean
            cur[3] = punct
            cur[4].append(clean)
        else:
            cur = ['word', [[(name, beats)]], clean, punct, [clean]]
            words.append(cur)
        if syllabic in ('single', 'end', None):
            cur = None

    # Scat written with hyphens (Uhh-uh-uh) is syllables, not a word: kept apart when the joined word
    # is in no dictionary and every syllable looks like scat.
    known = known_words()
    split = []
    for w in words:
        if w[0] == 'word' and len(w[1]) > 1 and w[2].lower() not in known and len(w[4]) == len(w[1]) \
                and all(SCAT.match(t.lower()) for t in w[4]):
            for k, (syl, t) in enumerate(zip(w[1], w[4])):
                split.append(['word', [syl], t, w[3] if k == len(w[1]) - 1 else '', [t]])
        else:
            split.append(w)
    words = split

    # Breaths at sentence marks, taken from the end of the word's last note when no rest follows.
    lines = [f'{a.lang} {first_tempo:g}']
    for i, w in enumerate(words):
        if w[0] == 'rest':
            lines.append(f'rest  {w[1]:g}')
            continue
        _, syls, text, punct, _ = w
        text = fixes.get(text, text)
        if a.lang == 'en':
            text = english_spelling(text)
        breath = 0.0
        nxt = words[i + 1] if i + 1 < len(words) else None
        if not a.no_breaths and punct and nxt is not None and nxt[0] == 'word':
            last = syls[-1][-1]
            if last[1] > a.breath * 2:
                breath = a.breath
                syls[-1][-1] = (last[0], last[1] - breath)
        notes = ','.join('~'.join(n for n, _ in s) for s in syls)
        beats = ','.join('~'.join(f'{b:g}' for _, b in s) for s in syls)
        lines.append(f'{text}  {notes}  {beats}')
        if breath:
            lines.append(f'breath  {breath:g}')
    open(a.out, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
