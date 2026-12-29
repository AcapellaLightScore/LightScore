"""A voice cut into phrases at its rests, so that it can be sung phrase by phrase: the start of a piece
is heard within seconds, and the phrases of all voices are rendered in the order of the music.

render.py sings every score with 0.4 s of silence before and after it (OFFSET_SEC). A phrase starting
at second t of the music therefore starts at sample t * RATE of the voice's file, where that file too
has its 0.4 s before beat 0; overlapping silences of neighbouring phrases simply add up.

Levels: a voice sung whole was scaled to its own loudest sample; phrases cannot wait for that, so all
are scaled alike (SCALE, from the measured peaks of the voice: 0.25-0.46 across the test scores), with
a soft limit just below full scale. The dynamics ('dyn' lines) are applied over the whole voice.
"""
import re

import numpy as np

from interpret import gain as interpreted
from sound import treat

RATE = 44100
OFFSET_SEC = 0.4
SCALE = 2.0            # raw peaks 0.25-0.46 (scores/*.txt): sung voices peak at about 0.5-0.9
LIMIT = 0.9            # above this the peaks are rounded off, never beyond 0.99
SPLIT = 0.5            # a rest at least this long ends a phrase
SPLIT_LONG = 0.2       # ... or this long, once a phrase has gone on for LONG seconds
LONG = 8.0
# A voice that doesn't rest (a held line, a round) is cut where a singer could breathe: at a written
# breath once a phrase has BREATH_AFTER seconds; else after a word on a note of at least HELD seconds
# once it has LONG seconds (FIRST_LONG for the voice's first phrase, so the piece is heard soon);
# after MOST seconds after any word. Each phrase is sung on its own, so at such a cut the voice ends
# its word and starts the next anew, a catch breath's worth.
BREATH_AFTER = 2.0
FIRST_LONG = 4.0
HELD = 0.4
MOST = 12.0


def rows_of(text: str):
    # '#' starts a comment at the line's start or after a space (F#3 is a note).
    rows = [re.sub(r'(^|\s)#.*$', '', l).split() for l in text.splitlines()]
    return [r for r in rows if r]


def seconds(row, beat: float) -> float:
    """How long one line of a score lasts (as render.py reads it)."""
    if row[0] in ('rest', 'breath'):
        return float(row[1]) * beat
    notes = row[1].split(',')
    beats = [sum(float(b) for b in x.split('~')) for x in row[2].split(',')]
    if len(beats) == 1 and len(notes) > 1:
        beats = beats * len(notes)
    return sum(beats) * beat


def last_note(row, beat: float) -> float:
    """How long a word's last note lasts: the one a singer could breathe after."""
    notes = row[1].split(',')
    beats = [sum(float(b) for b in x.split('~')) for x in row[2].split(',')]
    return (beats[-1] if len(beats) > 1 or len(notes) == 1 else beats[0]) * beat


def split(text: str):
    """(header line, phrases [{start, end, lines}] in seconds from beat 0, loudness points of the
    whole voice [(seconds in its file, dB, ramp)], length of the voice's file in seconds)."""
    rows = rows_of(text)
    header = ' '.join(rows[0][:2])
    beat = 60.0 / float(rows[0][1])
    phrases, loudness, t = [], [], 0.0
    current = None
    last = 0.0          # how long the last note of the current phrase lasts

    def close():
        nonlocal current
        if current and any(r[0] != 'rest' for r in current['rows']):
            while current['rows'][-1][0] == 'rest':                # trailing short rests: not needed
                current['end'] -= seconds(current['rows'].pop(), beat)
            current['lines'] = [' '.join(r) for r in current.pop('rows')]
            phrases.append(current)
        current = None

    body = rows[1:]

    def held_ahead(i, until):
        """The longest last note of the words from body[i] on that start before `until` (up to a breath or
        a rest that would end the phrase anyway)."""
        most, at = 0.0, t
        for r in body[i:]:
            if at >= until or r[0] == 'breath':
                break
            if r[0] == 'dyn':
                continue
            d = seconds(r, beat)
            if r[0] == 'rest':
                if d >= SPLIT_LONG:
                    break
            else:
                most = max(most, last_note(r, beat))
            at += d
        return most

    for i, r in enumerate(body):
        if r[0] == 'dyn':
            loudness.append((OFFSET_SEC + t, float(r[1]), len(r) > 2 and r[2] == 'ramp'))
            continue
        d = seconds(r, beat)
        if r[0] == 'rest':
            if current and (d >= SPLIT or (d >= SPLIT_LONG and t - current['start'] >= LONG)):
                close()
            elif current:
                current['rows'].append(r)
                current['end'] += d
            t += d
            continue
        if current:
            run = t - current['start']
            enough = FIRST_LONG if not phrases else LONG
            # After a held word, unless a longer one comes before MOST.
            if (r[0] == 'breath' and run >= BREATH_AFTER) or (r[0] != 'breath' and (run >= MOST or (
                    run >= enough and last >= HELD and last >= held_ahead(i, current['start'] + enough + 4)))):
                close()
        if current is None:
            current = {'start': t, 'end': t, 'rows': []}
        current['rows'].append(r)
        current['end'] += d
        last = last_note(r, beat) if r[0] != 'breath' else 0.0
        t += d
    close()
    return header, phrases, loudness, t + 2 * OFFSET_SEC


def gain_curve(points, n: int, smooth: float = 0.03) -> np.ndarray:
    """Loudness points (seconds, dB, ramp) as a gain per sample: a step changes within 60 ms (no click),
    a ramp runs from the point before. Before the first point: mf (0 dB)."""
    if not points:
        return np.ones(n)
    xs, ys, level = [0.0], [0.0], 0.0
    for t, db, ramp in sorted(points, key=lambda p: p[0]):
        if ramp:
            xs.append(max(xs[-1], t))
            ys.append(db)
        else:
            t0 = max(xs[-1], t - smooth)
            xs += [t0, t0 + 2 * smooth]
            ys += [level, db]
        level = db
    curve = np.interp(np.arange(n) / RATE, xs, ys)
    return 10 ** (curve / 20)


def level(wav: np.ndarray) -> np.ndarray:
    """The fixed scale, with the peaks above LIMIT rounded off (never beyond 0.99)."""
    x = wav * SCALE
    over = np.abs(x) > LIMIT
    if over.any():
        room = 0.99 - LIMIT
        x[over] = np.sign(x[over]) * (LIMIT + room * np.tanh((np.abs(x[over]) - LIMIT) / room))
    return x


class Voice:
    """One voice's file, put together from its phrases as they arrive."""
    def __init__(self, text: str, sound: dict | None = None, curves: dict | None = None):
        self.sound = sound            # the singer's fixed treatment (sound.py), if any
        self.curves = curves          # what the interpreter does with it (interpret.py), if asked for
        self.header, self.phrases, loudness, total = split(text)
        self.length = int(round(total * RATE))
        self.samples = np.zeros(int(round(total * RATE)) + RATE, np.float32)   # a second's room at the end
        self.gain = gain_curve(loudness, len(self.samples)).astype(np.float32)

    def score(self, k: int) -> str:
        return '\n'.join([self.header] + self.phrases[k]['lines']) + '\n'

    def start(self, k: int) -> int:
        return int(round(self.phrases[k]['start'] * RATE))

    def add(self, k: int, sung: np.ndarray):
        """A phrase sung before (as place() made it): only added in."""
        at = self.start(k)
        sung = sung[:max(0, len(self.samples) - at)]
        self.samples[at:at + len(sung)] += sung

    def place(self, k: int, raw: np.ndarray):
        """The phrase as heard (dynamics, level), and its first sample in the voice's file."""
        at = self.start(k)
        raw = raw[:max(0, len(self.samples) - at)]
        if self.sound:
            raw = treat(raw * SCALE, self.sound) / SCALE
        if self.curves:
            raw = raw * interpreted(raw * SCALE, RATE, at / RATE - OFFSET_SEC, self.curves)
        part = level(raw * self.gain[at:at + len(raw)])
        self.samples[at:at + len(part)] += part
        return part.astype(np.float32), at

    def whole(self) -> np.ndarray:
        return np.clip(self.samples[:self.length], -0.99, 0.99)
