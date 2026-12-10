"""One voice of a MusicXML score as a render.py score (lyrics, notes, beats).

  python musicxml_score.py SCORE.musicxml PART OUT.txt [--lang en] [--fix ot=of] [--octave 0] [--no-breaths]

PART is the part's id (P6) or its name (B). Syllables become words (begin/middle/end), tied notes one
note, notes without a syllable a melisma on the syllable before. At the end of a sentence part (comma,
full stop) a breath is taken from the last note when no rest follows.
"""
import argparse, re
import xml.etree.ElementTree as ET

STEPS = 'CDEFGAB'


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
    a = ap.parse_args()
    fixes = dict(f.split('=', 1) for f in a.fix)
    root = ET.parse(a.score).getroot()
    names = {sp.get('id'): sp.findtext('part-name') for sp in root.iter('score-part')}
    part = next(p for p in root.iter('part') if p.get('id') == a.part or names.get(p.get('id')) == a.part)
    tempo = next((float(s.get('tempo')) for s in root.iter('sound') if s.get('tempo')), 80.0)

    # Events: ('note', name, beats, syllable, syllabic, tie_stop) or ('rest', beats).
    events, divisions = [], 1
    for m in part.findall('measure'):
        d = m.find('attributes/divisions')
        if d is not None:
            divisions = int(d.text)
        for n in m.findall('note'):
            if n.find('chord') is not None or n.find('grace') is not None:
                continue
            beats = int(n.findtext('duration')) / divisions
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
    words, cur, rests = [], None, []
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
        clean = re.sub(r'[^\w\'’-]', '', text)
        punct = text[len(text.rstrip('.,;:!?')):]
        if syllabic in ('middle', 'end') and cur is not None:
            cur[1].append([(name, beats)])
            cur[2] += clean
            cur[3] = punct
        else:
            cur = ['word', [[(name, beats)]], clean, punct]
            words.append(cur)
        if syllabic in ('single', 'end', None):
            cur = None

    # Breaths at sentence marks, taken from the end of the word's last note when no rest follows.
    lines = [f'{a.lang} {tempo:g}']
    for i, w in enumerate(words):
        if w[0] == 'rest':
            lines.append(f'rest  {w[1]:g}')
            continue
        _, syls, text, punct = w
        text = fixes.get(text, text)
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
