"""Piano staves: kept out of the note scoring, scored softly on their own (owner, 2026-12-17).

LightScore is a rehearsal app. A piano part, whether a rehearsal reduction or a real accompaniment,
is worth having, but it is not what the 99 % target is about. So:

- `split` takes the piano parts out of a score before the voices are compared. A part is piano if
  its name says so (Piano, Pno., Pf., Klavier, Keyboard, Organ, Orgel, Accompaniment), on either side.
- `soft` compares the piano parts measure by measure, through the measure alignment of the voices:
  - coverage: GT measures with piano notes where the reading has piano notes;
  - plausible: measures whose pitch classes mostly match (precision >= 0.75 and recall >= 0.5 on
    the sets of pitch classes);
  - note_f1: notes matched by pitch class within a sixteenth of the GT onset (octave and length
    ignored).

None of these enter note_accuracy.
"""

from __future__ import annotations

import collections
import re

import music21 as m21

_NAME = re.compile(r"\b(piano|pno|pf|klavier|keyboard|organ|orgel|accomp)", re.I)
PLAUSIBLE_PRECISION, PLAUSIBLE_RECALL, ONSET_TOLERANCE = 0.75, 0.5, 0.25


def is_piano(part) -> bool:
    """By the part's name; the instrument only when the part has no name (MuseScore files often
    keep the default instrument "Piano" for sung parts: Dance With Somebody, every voice)."""
    names = [part.partName or ""]  # music21 fills a missing abbreviation from the instrument ("Pno")
    if not names[0].strip():
        try:
            inst = part.getInstrument(returnDefault=False)
        except Exception:  # noqa: BLE001
            inst = None
        if inst is not None:
            names = [inst.instrumentName or ""]
    return any(_NAME.search(n) for n in names)


def split(score: m21.stream.Score) -> list:
    """Removes the piano parts from score (in place) and returns them."""
    out = [p for p in score.parts if is_piano(p)]
    for p in out:
        score.remove(p)
    return out


def _measures(parts: list) -> list[tuple[str, list[tuple[float, int]]]]:
    """Per measure, in written order: (label as scaneval.events gives it, [(onset in quarters, midi)]),
    the notes of all piano staves together."""
    rows: list[tuple[str, list]] = []
    for k, p in enumerate(parts):
        for i, m in enumerate(p.getElementsByClass(m21.stream.Measure)):
            label = str(m.measureNumberWithSuffix() if hasattr(m, "measureNumberWithSuffix") else m.number)
            notes = [(float(n.getOffsetInHierarchy(m)), pt.midi) for n in m.recurse().notes
                     if not n.duration.isGrace for pt in n.pitches]
            if k == 0:
                rows.append((label, notes))
            elif i < len(rows):
                rows[i][1].extend(notes)
    return rows


def _occurrences(labels) -> list[tuple[str, int]]:
    seen: collections.Counter = collections.Counter()
    out = []
    for lab in labels:
        out.append((lab, seen[lab]))
        seen[lab] += 1
    return out


def soft(gt_parts: list, pred_parts: list, pairs: list[tuple[str | None, str | None]]) -> dict | None:
    """pairs: the voices' measure alignment, (GT label, prediction label) in order. None if the GT
    has no piano."""
    if not gt_parts:
        return None
    g_rows, p_rows = _measures(gt_parts), _measures(pred_parts) if pred_parts else []
    g_at = dict(zip(_occurrences(l for l, _ in g_rows), (n for _, n in g_rows)))
    p_at = dict(zip(_occurrences(l for l, _ in p_rows), (n for _, n in p_rows)))
    gl, pl = collections.Counter(), collections.Counter()
    c = collections.Counter()
    seen_g = set()
    for g, p in pairs:
        gk = (g, gl[g]) if g is not None else None
        pk = (p, pl[p]) if p is not None else None
        if g is not None:
            gl[g] += 1
        if p is not None:
            pl[p] += 1
        if gk is None or gk not in g_at:
            continue
        seen_g.add(gk)
        gn, pn = g_at[gk], p_at.get(pk, []) if pk else []
        _measure(gn, pn, c)
    for gk, gn in g_at.items():  # GT measures the voices' alignment did not reach
        if gk not in seen_g:
            _measure(gn, [], c)
    def ratio(a, b):
        return round(a / b, 4) if b else None
    prec, rec = ratio(c["matched"], c["pred_notes"]), ratio(c["matched"], c["gt_notes"])
    return {"piano_read": bool(pred_parts),
            "coverage": ratio(c["covered"], c["measures"]),
            "plausible": ratio(c["plausible"], c["measures"]),
            "note_f1": round(2 * prec * rec / (prec + rec), 4) if prec and rec else 0.0,
            "counts": dict(c)}


def _measure(gn: list, pn: list, c: collections.Counter) -> None:
    c["gt_notes"] += len(gn)
    c["pred_notes"] += len(pn)
    if not gn:
        return
    c["measures"] += 1
    if not pn:
        return
    c["covered"] += 1
    gs, ps = {m % 12 for _, m in gn}, {m % 12 for _, m in pn}
    if len(gs & ps) / len(ps) >= PLAUSIBLE_PRECISION and len(gs & ps) / len(gs) >= PLAUSIBLE_RECALL:
        c["plausible"] += 1
    free = list(pn)
    for on, m in sorted(gn):
        hit = next((x for x in free if x[1] % 12 == m % 12 and abs(x[0] - on) <= ONSET_TOLERANCE), None)
        if hit is not None:
            free.remove(hit)
            c["matched"] += 1
