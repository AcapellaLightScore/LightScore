"""One voice of the app's own timeline as a render.py score: the notes exactly as the app plays them
(repeats played out, swing applied), so the singing lines up with the app's cursor and voice light.

A part: {"id", "name", "notes": [{"start": beat, "dur": beats, "midi": n, "lyric"?: text,
"join"?: bool (the word goes on at the next syllable), "extend"?: bool, "sing"?: how (balance.py)}]}, beats in quarter notes;
the timeline's "bpm" turns them into seconds (one tempo, as the app plays a piece today).

  python timeline_score.py TIMELINE.json PART_ID OUT.txt [--lang de]
"""
import argparse, json, math, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from g2p import words_of  # noqa: E402
from balance import check as check_sing  # noqa: E402
from musicxml_score import score_lines  # noqa: E402

NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']


def note_name(midi: float) -> str:
    m = int(round(midi))
    return f'{NAMES[m % 12]}{m // 12 - 1}'


def one_line(notes: list[dict]) -> list[dict]:
    """A part as one line of notes: of notes starting together the highest (a divisi's top), and a
    note still sounding when the next starts is cut there."""
    out = []
    for n in sorted(notes, key=lambda n: (n['start'], -n['midi'])):
        if out and n['start'] < out[-1]['start'] + 1e-6:
            continue
        if out and n['start'] < out[-1]['start'] + out[-1]['dur'] - 1e-6:
            out[-1] = {**out[-1], 'dur': n['start'] - out[-1]['start']}
        out.append(n)
    return out


def timeline_lines(part: dict, bpm: float, lang: str) -> list[str]:
    sec = 60.0 / bpm
    events, pos, joined = [], 0.0, False
    for n in one_line(part['notes']):
        gap = n['start'] - pos
        if gap > 1e-6:
            events.append(['rest', gap * sec])
        text = (n.get('lyric') or '').strip() or None
        syllabic = None
        if text is not None:
            join = bool(n.get('join'))
            syllabic = ('middle' if join else 'end') if joined else ('begin' if join else 'single')
            joined = join
        events.append(['note', note_name(n['midi']), n['dur'] * sec, text, syllabic, False])
        pos = n['start'] + n['dur']
    first = next((n.get('lyric') for n in part['notes'] if words_of(n.get('lyric') or '')), 'a')
    # Lengths are in seconds: the score's tempo line says 60, one beat a second.
    return score_lines(events, lang, 60.0, first_lyric=first)


def check(timeline: dict) -> None:
    """Raises ValueError for a timeline the renderer cannot take."""
    bpm = timeline.get('bpm')
    if not isinstance(bpm, (int, float)) or not 20 <= bpm <= 400:
        raise ValueError('timeline.bpm: 20 to 400')
    parts = timeline.get('parts')
    if not isinstance(parts, list) or not parts:
        raise ValueError('timeline.parts: a list of parts')
    total = 0
    for p in parts:
        if not isinstance(p.get('id'), str) or not isinstance(p.get('notes'), list):
            raise ValueError('timeline.parts[]: id and notes')
        if not isinstance(p.get('of', ''), str):
            raise ValueError('timeline.parts[]: of is the id of a part')
        for n in p['notes']:
            for k in ('start', 'dur', 'midi'):
                v = n.get(k)
                if not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
                    raise ValueError(f'timeline note: {k} must be a number >= 0')
            if n['midi'] > 127:
                raise ValueError('timeline note: midi up to 127')
            if 'sing' in n:
                check_sing(n['sing'])
        total += len(p['notes'])
    if total > 50_000:
        raise ValueError('timeline: at most 50,000 notes')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('timeline')
    ap.add_argument('part')
    ap.add_argument('out')
    ap.add_argument('--lang', default='de')
    a = ap.parse_args()
    with open(a.timeline, encoding='utf-8') as f:
        tl = json.load(f)
    check(tl)
    part = next(p for p in tl['parts'] if p['id'] == a.part)
    lines = timeline_lines(part, tl['bpm'], a.lang)
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
