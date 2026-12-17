"""Divided voices as lines of their own.

A staff of a choir score sometimes carries two or three notes at once: a chord, or a second voice
with its own rhythm. For singers every line must be one voice. So a part that divides anywhere in
the piece gets extra parts for the upper notes: "<name> 1" for the top notes and, if it ever
divides in three, "<name> 2" for the middle ones. With two voices of their own rhythm on a staff,
"upper" is the voice with the stems up, also where the two cross. The part itself keeps the lowest notes and runs
through. Where the part is not divided, the extra lines sing the same notes as the part.

    needs(score)          -> {part index: number of extra lines (0-2)}
    split(score, extras)  -> (new score, layout); layout[i] = (original part index, line), line 0 =
                             the part itself, 1 = top notes, 2 = middle notes
"""
from __future__ import annotations

import copy

import music21 as m21

MAX_EXTRA = 2


def _visible(el) -> bool:
    return not (isinstance(el, m21.note.Rest) and el.style.hideObjectOnPrint)


def _voices(meas) -> list[list]:
    """The measure's voices as lists of (offset in measure, element); notes outside a Voice count
    as one more voice. Chord symbols are left out."""
    out = []
    for v in meas.voices:
        out.append([(float(e.getOffsetInHierarchy(meas)), e) for e in v.notesAndRests
                    if not isinstance(e, m21.harmony.Harmony)])
    direct = [(float(e.offset), e) for e in meas.notesAndRests if not isinstance(e, m21.harmony.Harmony)]
    if direct:
        out.append(direct)
    return _join_sequential(out)


def _join_sequential(voices: list[list]) -> list[list]:
    """Voices that never sound at the same time and have the same stem direction are one voice
    written in pieces (Mondlicht, bass m4: the lower voice continues after a rest as "voice 3").
    Counting them apart would give the part a line too many."""
    def spans(v):
        return [(o, o + float(e.quarterLength)) for o, e in v if not isinstance(e, m21.note.Rest)]
    out: list[list] = []
    for v in voices:
        for w in out:
            sv, sw = _stem(_pitched(v)), _stem(_pitched(w))
            if _pitched(v) and _pitched(w) and sv == sw and not any(a < d and c < b for a, b in spans(v) for c, d in spans(w)):
                keep = {id(e) for _, e in w if not isinstance(e, m21.note.Rest)}
                taken = spans(v)
                w[:] = sorted([(o, e) for o, e in w if id(e) in keep
                               or not any(o < b and a < o + float(e.quarterLength) for a, b in taken)]
                              + [(o, e) for o, e in v if not isinstance(e, m21.note.Rest)], key=lambda x: x[0])
                break
        else:
            out.append(list(v))
    return out


def _pitched(voice) -> list:
    return [e for _, e in voice if isinstance(e, (m21.note.Note, m21.chord.Chord))]


def _height(voice) -> float:
    ps = [p.midi for e in _pitched(voice) for p in e.pitches]
    return sum(ps) / len(ps) if ps else -1.0


def _stem(notes) -> str | None:
    c = {"up": 0, "down": 0}
    for e in notes:
        d = getattr(e, "stemDirection", None)
        if d in c:
            c[d] += 1
    return "up" if c["up"] > c["down"] else "down" if c["down"] > c["up"] else None


def _upper_first(voices: list[list]) -> list[list]:
    """Voices of one measure from the upper to the lower one. Who is who is told by the stems (up =
    upper voice, down = lower voice), which stay with a voice when two voices cross; the order
    of the voices in a file does not (Mondlicht: the lower voice comes first in 18 measures).
    Without stems the pitch decides."""
    rank = {"up": 0, None: 1, "down": 2}
    return sorted(voices, key=lambda v: (rank[_stem(_pitched(v))], -_height(v)))


def upper_first(voices: list) -> list:
    """The same for music21 Voice objects (used when a score is written as ScoreText)."""
    keyed = [([(float(e.offset), e) for e in v.notesAndRests], v) for v in voices]
    order = _upper_first([k for k, _ in keyed])
    return [next(v for k, v in keyed if k is o) for o in order]


def _lines(meas) -> int:
    vs = [v for v in _voices(meas) if _pitched(v)]
    chord = max((len({p.midi for p in e.pitches}) for v in vs for e in _pitched(v)
                 if isinstance(e, m21.chord.Chord)), default=1)
    return max(len(vs), chord, 1)


def needs(score: m21.stream.Score) -> dict[int, int]:
    out = {}
    for i, part in enumerate(score.parts):
        n = max((_lines(m) for m in part.getElementsByClass(m21.stream.Measure)), default=1)
        if n > 1:
            out[i] = min(MAX_EXTRA, n - 1)
    return out


def _pick(el, line: int):
    """The note of a chord that belongs to a line (0 lowest, 1 top, 2 second from the top; a line the
    chord has no note for sings the lowest)."""
    if not isinstance(el, m21.chord.Chord):
        return el
    notes = sorted(el.notes, key=lambda n: n.pitch.midi)
    src = notes[0] if line == 0 or (line == 2 and len(notes) < 3) else notes[-1] if line == 1 else notes[-2]
    n = m21.note.Note(src.pitch)
    n.duration = copy.deepcopy(el.duration)
    n.tie = copy.deepcopy(src.tie or el.tie)
    n.lyrics = copy.deepcopy(el.lyrics)
    return n


def _reduce(meas, line: int, own_rests: bool = False) -> None:
    """Rewrite one measure (of a copied part) so that it holds only the notes of one line.
    own_rests: the voices on the staff are different singers (a closed score, S/A on one staff): a
    line keeps its own voice, rests included, and does not take over the other voice's notes."""
    voices = _voices(meas)
    active = _upper_first([v for v in voices if _pitched(v)])
    if len(active) >= 2 and own_rests:
        own = active[-1] if line == 0 or (line == 2 and len(active) < 3) else active[0] if line == 1 else active[1]
        chosen = [(o, e) for o, e in own if not isinstance(e, m21.note.Rest) or _visible(e)]
    elif len(active) >= 2:
        own = active[-1] if line == 0 or (line == 2 and len(active) < 3) else active[0] if line == 1 else active[1]
        # In a measure with several voices a line rests only where no voice sings: where its own
        # voice has a rest (printed or not; ScoreText cannot tell the two apart, so the rule must
        # not depend on it), it follows the notes of the other voices that fit into that rest.
        chosen = [(o, e) for o, e in own if not isinstance(e, m21.note.Rest)]
        spans = [(o, o + float(e.quarterLength)) for o, e in chosen]
        for other in (v for v in active if v is not own):
            for o, e in other:
                end = o + float(e.quarterLength)
                if isinstance(e, m21.note.Rest) or any(o < b and a < end for a, b in spans):
                    continue
                chosen.append((o, e)); spans.append((o, end))
        for o, e in own:  # the rests that remain
            end = o + float(e.quarterLength)
            if isinstance(e, m21.note.Rest) and _visible(e) and not any(o < b and a < end for a, b in spans):
                chosen.append((o, e))
    else:
        src = active[0] if active else (voices[0] if voices else [])
        chosen = [(o, e) for o, e in src if _visible(e)]
    chosen = [(o, _pick(e, line)) for o, e in sorted(chosen, key=lambda x: x[0])]
    for v in list(meas.voices):
        meas.remove(v)
    for e in list(meas.notesAndRests):
        meas.remove(e)
    for o, e in chosen:
        if e.activeSite is not None:
            e.activeSite.remove(e)
        meas.insert(o, e)


def _line_of(part, line: int, name: str, pid: str, own_rests: bool = False):
    q = copy.deepcopy(part)
    for sp in list(q.recurse().getElementsByClass(m21.spanner.Spanner)):  # slurs etc. would point at removed notes
        if isinstance(sp, m21.spanner.RepeatBracket):  # ending brackets span measures, which stay
            continue
        q.remove(sp, recurse=True)
    for meas in q.getElementsByClass(m21.stream.Measure):
        _reduce(meas, line, own_rests)
    q.partName, q.id = name, pid
    q.partAbbreviation = None
    return q


def split(score: m21.stream.Score, extras: dict[int, int] | None = None, own_rests: bool = False):
    """extras: number of extra lines per part index (default: what the part needs). A part can be
    given more lines than it needs (to match another reading of the same piece): they then repeat
    the part. Parts with no extra line are passed on untouched. own_rests: see _reduce."""
    extras = needs(score) if extras is None else extras
    out = m21.stream.Score()
    if score.metadata is not None:
        out.insert(0, copy.deepcopy(score.metadata))
    layout = []
    for i, part in enumerate(score.parts):
        n = min(MAX_EXTRA, int(extras.get(i, 0)))
        if n <= 0:
            out.insert(0, part); layout.append((i, 0))
            continue
        name = part.partName or str(part.id)
        for line in range(1, n + 1):
            out.insert(0, _line_of(part, line, f"{name} {line}", f"{part.id}-div{line}", own_rests)); layout.append((i, line))
        out.insert(0, _line_of(part, 0, name, str(part.id), own_rests)); layout.append((i, 0))
    return out, layout
