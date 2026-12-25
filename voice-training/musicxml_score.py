"""One voice of a MusicXML score as a render.py score (lyrics, notes, beats).

  python musicxml_score.py SCORE.musicxml PART OUT.txt [--lang en] [--fix ot=of] [--octave 0] [--no-breaths]

PART is the part's id (P6) or its name (B). Tempo changes are folded into the lengths (all beats are
at the first tempo). Syllables become words (begin/middle/end), tied notes one
note, notes without a syllable a melisma on the syllable before.
Breaths only where the score marks one (breath mark, caesura): at the end of a following rest, or
taken from the end of the marked note. Dynamics (ppp..fff) and hairpins become 'dyn' lines (dB, a
ramp for a hairpin) that render.py turns into a loudness curve; a part without any takes those of
the other parts.
"""
import argparse, re
import xml.etree.ElementTree as ET

from g2p import plain_letters, words_of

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


# Dynamics as loudness relative to mf (dB), kept flat on purpose (owner: a few dB between pp and ff;
# practice tracks must stay audible); a hairpin without a marking at its end moves one step.
LEVELS = {'ppp': -6.0, 'pp': -4.5, 'p': -3.0, 'mp': -1.5, 'mf': 0.0, 'f': 1.5, 'ff': 3.0, 'fff': 4.5, 'fp': -3.0}
STEP = 1.5


def dynamics_of(part, by_tags=None):
    """(written position in quarter beats, kind, value): dynamics ('dyn', dB) and hairpins
    ('cresc'/'dim' start, 'stop'), in the order of the part, positioned like its notes."""
    out, pos, div = [], 0.0, 1
    for m in part.findall('measure'):
        d = m.find('attributes/divisions')
        if d is not None:
            div = int(d.text)
        for el in m:
            if el.tag == 'note':
                if el.find('chord') is None and el.find('grace') is None:
                    pos += int(el.findtext('duration')) / div
            elif el.tag == 'direction':
                off = el.findtext('offset')
                at = pos + (int(off) / div if off else 0.0)
                for dt in el.findall('direction-type'):
                    for dyn in dt.findall('dynamics'):
                        for c in dyn:
                            if c.tag in LEVELS:
                                out.append((at, 'dyn', LEVELS[c.tag]))
                    for w in dt.findall('wedge'):
                        kind = {'crescendo': 'cresc', 'diminuendo': 'dim', 'stop': 'stop'}.get(w.get('type'))
                        if kind:
                            out.append((at, kind, None))
    return out


def loudness_points(marks):
    """Marks to points (position, dB, ramp): a dynamic sets the level; a hairpin ramps from the level at
    its start to the dynamic at (or within a beat after) its end, else one step up or down."""
    marks = sorted(marks, key=lambda m: m[0])
    points, level, open_pin = [], 0.0, None
    for i, (at, kind, val) in enumerate(marks):
        if kind == 'dyn':
            if not (open_pin is None and points and abs(points[-1][0] - at) < 1e-6 and points[-1][1] == val):
                points.append((at, val, False))
            level = val
        elif kind in ('cresc', 'dim'):
            open_pin = (at, kind)
            points.append((at, level, False))
        elif kind == 'stop' and open_pin:
            target = next((v for p, k, v in marks[i + 1:] if k == 'dyn' and p <= at + 1.0), None)
            if target is None:
                target = level + (STEP if open_pin[1] == 'cresc' else -STEP)
                target = min(LEVELS['fff'], max(LEVELS['ppp'], target))
            points.append((at, target, True))
            level, open_pin = target, None
    return points


def note_name(step: str, alter: int, octave: int) -> str:
    return step + {1: '#', -1: 'b', 0: ''}.get(alter, '') + str(octave)


def score_lines(events, lang: str, tempo: float, fixes: dict | None = None, first_lyric: str = 'a',
                breath_beats: float = 0.5) -> list[str]:
    """Events of one voice (['note', name, beats, syllable, syllabic, breath after], ['rest', beats],
    ['dyn', dB, ramp]) as the lines of a render.py score: syllables joined to words, melismas, a note
    without a syllable after a rest repeating the last one, scat kept apart, marked breaths."""
    fixes = fixes or {}
    # Words: ['word', syllables (each a list of (note, beats)), text, punctuation, syllable texts, breath
    # after it]; ['rest', beats, breath at its end]; ['dyn', dB, ramp].
    words, cur, last_syllable = [], None, None

    def last_sung():
        return next((w for w in reversed(words) if w[0] != 'dyn'), None)

    for e in events:
        if e[0] == 'dyn':
            words.append(e)
            continue
        if e[0] == 'rest':
            if words and words[-1][0] == 'rest':
                words[-1][1] += e[1]
            else:
                words.append(['rest', e[1], False])
            cur = None
            continue
        _, name, beats, text, syllabic, breath = e
        # Without a letter (a verse's "2.", "…", a lone dash) it is no syllable: sung on like a note without text.
        if text is not None:
            text = plain_letters(text)
            if not words_of(text):
                if syllabic in ('single', 'end', None):
                    cur = None
                text = None
        if text is None:
            # A melisma: the note belongs to the syllable before.
            lw = last_sung()
            if lw is not None and lw[0] == 'word':
                lw[1][-1].append((name, beats))
                lw[5] = lw[5] or breath
                continue
            # No syllable after a rest: choir scores mean the last one again (never drop the note,
            # or this voice falls out of time with the others).
            text, syllabic = (last_syllable or (re.sub(r'[^\w\'’-]', '', plain_letters(first_lyric)) if words_of(first_lyric) else 'a')), 'single'
        clean = re.sub(r'[^\w\'’-]', '', text)
        last_syllable = clean or last_syllable
        punct = text[len(text.rstrip('.,;:!?')):]
        # A syllable cut at an apostrophe (Ev' | ry-bo-dy) is often marked single: it still begins the word.
        joined = False
        lw = last_sung()
        if syllabic in ('begin', 'middle', 'end') and cur is None and lw is not None and lw[0] == 'word' and lw[2].endswith(("'", '’')):
            cur, joined = lw, True
        if (syllabic in ('middle', 'end') or joined) and cur is not None:
            cur[1].append([(name, beats)])
            cur[2] += clean
            cur[3] = punct
            cur[4].append(clean)
            cur[5] = cur[5] or breath
        else:
            cur = ['word', [[(name, beats)]], clean, punct, [clean], breath]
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
                last = k == len(w[1]) - 1
                split.append(['word', [syl], t, w[3] if last else '', [t], w[5] if last else False])
        else:
            split.append(w)
    words = split

    # A marked breath: at the end of the rest that follows, else taken from the end of the marked note.
    for i, w in enumerate(words):
        if w[0] == 'word' and w[5]:
            nxt = next((x for x in words[i + 1:] if x[0] != 'dyn'), None)
            if nxt is not None and nxt[0] == 'rest':
                nxt[2] = True
                w[5] = False
    lines = [f'{lang} {tempo:g}']
    last_text = ''
    for w in words:
        if w[0] == 'dyn':
            lines.append(f"dyn  {w[1]:g}" + ('  ramp' if w[2] else ''))
            continue
        if w[0] == 'rest':
            b = min(breath_beats, w[1] * 0.5) if w[2] else 0.0
            if w[1] - b > 1e-6:
                lines.append(f'rest  {w[1] - b:g}')
            if b:
                lines.append(f'breath  {b:g}')
            continue
        _, syls, text, punct, _, breath = w
        text = fixes.get(text, text)
        if lang == 'en':
            text = english_spelling(text)
        # A line is "word notes beats": a lyric of punctuation only ("—", "…") would leave no word, and
        # the line's own keywords as a lyric would be read as a rest, breath or dynamic.
        text = text or last_text or re.sub(r'[^\w\'’-]', '', first_lyric) or 'a'
        if text in ('rest', 'breath', 'dyn'):
            text = text.capitalize()
        last_text = text
        b = 0.0
        if breath:
            last = syls[-1][-1]
            b = min(breath_beats, last[1] * 0.4)
            syls[-1][-1] = (last[0], last[1] - b)
        notes = ','.join('~'.join(n for n, _ in s) for s in syls)
        beats = ','.join('~'.join(f'{x:g}' for _, x in s) for s in syls)
        lines.append(f'{text}  {notes}  {beats}')
        if b:
            lines.append(f'breath  {b:g}')
    return lines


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
    marks = dynamics_of(part)
    if not marks:
        # Many scores mark dynamics in one part only: the others follow it.
        marks = sorted({m for p in root.iter('part') for m in dynamics_of(p)}, key=lambda m: m[0])
    pending = loudness_points(marks)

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
            # Loudness marks reached by now go in before this note.
            while pending and pending[0][0] <= pos + 1e-6:
                at, db, ramp = pending.pop(0)
                events.append(['dyn', db, ramp])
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
            breath = not a.no_breaths and (n.find('notations/articulations/breath-mark') is not None
                                           or n.find('notations/articulations/caesura') is not None)
            if tie_stop and events and events[-1][0] == 'note' and text is None:
                events[-1][2] += beats          # tied: one longer note
                events[-1][5] = events[-1][5] or breath
                continue
            events.append(['note', name, beats, text, syllabic, breath])
    for at, db, ramp in pending:
        events.append(['dyn', db, ramp])

    lines = score_lines(events, a.lang, first_tempo, fixes, first_lyric, a.breath)
    open(a.out, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
