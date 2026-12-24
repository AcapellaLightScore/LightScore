"""Compare a predicted MusicXML against ground truth.

Pipeline:
  1. extract events (scaneval.events): per staff, per written measure,
     voice/chord-agnostic (onset, pitch, duration) + tie + lyric
  2. match parts (by order if counts agree, else greedy by similarity)
  3. align measure sequences per part (Needleman-Wunsch), so a dropped or
     duplicated measure costs only that measure, not everything after it
  4. inside aligned measures, match notes and classify every difference:
       exact match            -> correct
       same onset+duration    -> pitch error   (spelling-only errors tracked separately)
       same onset+pitch       -> duration error
       otherwise              -> missing (GT only) / extra (prediction only)
     on matched notes also compare tie and lyric
  5. aggregate into category error rates and the headline "note accuracy"

Note accuracy = 1 - (pitch + duration + missing + extra) / GT notes.
This is the number the 99.9 % target refers to. Lyrics, ties, key/time
signatures and dynamics are reported as their own accuracies.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field, replace
from fractions import Fraction
from pathlib import Path

from . import events
from .events import MeasureEv, NoteEv, PartEv, ScoreEv



@dataclass
class Counts:
    gt_notes: int = 0
    pred_notes: int = 0
    correct: int = 0
    pitch: int = 0
    spelling_only: int = 0  # same MIDI pitch, different spelling (e.g. F# vs Gb); not counted as error
    octave: int = 0  # subset of pitch errors that are whole octaves off (diagnostic only)
    duration: int = 0
    missing: int = 0
    extra: int = 0
    gt_rests: int = 0
    rest_errors: int = 0
    gt_ties: int = 0
    tie_errors: int = 0
    gt_lyrics: int = 0
    lyric_errors: int = 0
    lyric_copied: int = 0  # syllables on notes the GT leaves without text, printed at that spot in another part: not counted (diagnostic)
    gt_measures: int = 0
    measures_missing: int = 0
    measures_extra: int = 0
    gt_sig_changes: int = 0
    sig_errors: int = 0
    gt_dynamics: int = 0
    dynamic_errors: int = 0

    def add(self, other: "Counts") -> None:
        for k, v in asdict(other).items():
            setattr(self, k, getattr(self, k) + v)

    @property
    def note_errors(self) -> int:
        return self.pitch + self.duration + self.missing + self.extra


def _acc(err: int, total: int) -> float | None:
    if total == 0:
        return None if err == 0 else 0.0
    return max(0.0, 1.0 - err / total)


@dataclass
class ErrorItem:
    part: str
    gt_measure: str | None
    pred_measure: str | None
    kind: str
    gt: str = ""
    pred: str = ""
    part_index: int = -1  # GT part index (0-based); -1 for a predicted part without GT counterpart


@dataclass
class Result:
    counts: Counts
    per_part: dict[str, Counts]
    errors: list[ErrorItem] = field(default_factory=list)
    part_mapping: list[tuple[str, str | None]] = field(default_factory=list)
    # GT part index -> (prediction part index or None, [(gt measure number, pred measure number)]) as aligned
    alignment: dict[int, tuple[int | None, list[tuple[str | None, str | None]]]] = field(default_factory=dict)
    # set by evaluate_files when divided voices were split into lines (scaneval.divisi): the events
    # actually compared, and for every compared prediction part (original part index, line)
    gt_ev: ScoreEv | None = None
    pred_ev: ScoreEv | None = None
    pred_layout: list[tuple[int, int]] | None = None
    # set by evaluate_files: verses beyond the first, repeat signs / endings / jump marks, order of
    # performance (structure_metrics)
    structure: dict | None = None
    # set by evaluate_files when the GT has a piano part (scaneval.piano.soft); not in note_accuracy
    piano: dict | None = None
    # set by evaluate_files when the GT has percussion (scaneval.percussion.soft); not in note_accuracy
    percussion: dict | None = None
    # set by evaluate_files: the slurs (scaneval.slurs.soft); not in note_accuracy
    slurs: dict | None = None

    def summary(self) -> dict:
        c = self.counts
        return {
            "note_accuracy": _acc(c.note_errors, c.gt_notes),
            "pitch_accuracy": _acc(c.pitch, c.gt_notes),
            "duration_accuracy": _acc(c.duration, c.gt_notes),
            "lyric_accuracy": _acc(c.lyric_errors, c.gt_lyrics),
            "tie_accuracy": _acc(c.tie_errors, c.gt_ties),
            "rest_accuracy": _acc(c.rest_errors, c.gt_rests),
            "measure_accuracy": _acc(c.measures_missing + c.measures_extra, c.gt_measures),
            "signature_accuracy": _acc(c.sig_errors, c.gt_sig_changes),
            "dynamics_accuracy": _acc(c.dynamic_errors, c.gt_dynamics),
            "note_errors": c.note_errors,
            "octave_errors": c.octave,
            "counts": asdict(c),
            **({k: self.structure[k] for k in ("verse_accuracy", "structure_accuracy", "order_accuracy")}
               | {"structure_counts": self.structure["counts"]} if self.structure else {}),
            **({"piano": self.piano} if self.piano else {}),
            **({"slurs": self.slurs} if self.slurs else {}),
            **({"percussion": self.percussion} if self.percussion else {}),
        }


# --------------------------------------------------------------------------- helpers


def _fmt(n: NoteEv) -> str:
    p = n.spelling or "rest"
    return f"{p}@{n.offset} dur={n.duration}" + (f" '{n.lyric}'" if n.lyric else "")


LYRIC_W = 0.5  # a wrong syllable (counted twice in a symmetric diff) ~ one note error
GAP_PENALTY = 1.0  # structural cost of declaring a measure missing/extra


def _bags(m: MeasureEv) -> tuple[Counter, Counter]:
    return Counter(n.key() for n in m.notes), Counter((n.key(), n.lyric) for n in m.notes if n.lyric)


def _symdiff(a: Counter, b: Counter) -> int:
    return sum((a - b).values()) + sum((b - a).values())


def align_measures(g: list[MeasureEv], p: list[MeasureEv]) -> list[tuple[int | None, int | None]]:
    """Global alignment in note units, so the chosen alignment is the one that
    explains the prediction with the fewest note errors:
      substitution = notes/rests not shared (symmetric difference)
      gap          = all notes/rests of the measure + GAP_PENALTY
    Repeated identical measures (common in choral writing) are disambiguated by lyrics."""
    n, m = len(g), len(p)
    gb, pb = [_bags(x) for x in g], [_bags(x) for x in p]

    def gap(b: tuple[Counter, Counter]) -> float:
        return sum(b[0].values()) + GAP_PENALTY + LYRIC_W * sum(b[1].values())

    INF = float("inf")
    D = [[INF] * (m + 1) for _ in range(n + 1)]
    B = [[0] * (m + 1) for _ in range(n + 1)]  # 0 diag, 1 up (gt gap), 2 left (pred gap)
    D[0][0] = 0.0
    for i in range(1, n + 1):
        D[i][0], B[i][0] = D[i - 1][0] + gap(gb[i - 1]), 1
    for j in range(1, m + 1):
        D[0][j], B[0][j] = D[0][j - 1] + gap(pb[j - 1]), 2
    # banded around the diagonal for speed; band wide enough for real-world drift
    band = max(20, abs(n - m) + 20)
    for i in range(1, n + 1):
        lo, hi = max(1, i - band), min(m, i + band)
        for j in range(lo, hi + 1):
            sub = _symdiff(gb[i - 1][0], pb[j - 1][0]) + LYRIC_W * _symdiff(gb[i - 1][1], pb[j - 1][1])
            diag = D[i - 1][j - 1] + sub
            up = D[i - 1][j] + gap(gb[i - 1])
            left = D[i][j - 1] + gap(pb[j - 1])
            best = min(diag, up, left)
            D[i][j] = best
            B[i][j] = 0 if best == diag else (1 if best == up else 2)
    pairs: list[tuple[int | None, int | None]] = []
    i, j = n, m
    while i > 0 or j > 0:
        b = B[i][j] if i > 0 and j > 0 else (1 if i > 0 else 2)
        if b == 0:
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif b == 1:
            pairs.append((i - 1, None))
            i -= 1
        else:
            pairs.append((None, j - 1))
            j -= 1
    pairs.reverse()
    return pairs


def _pop_first(pool: list[NoteEv], pred) -> NoteEv | None:
    for idx, x in enumerate(pool):
        if pred(x):
            return pool.pop(idx)
    return None


def compare_measure(gm: MeasureEv, pm: MeasureEv, part: str, c: Counts, errs: list[ErrorItem],
                    printed: set | None = None) -> None:
    g_notes = gm.pitched()
    p_pool = pm.pitched()
    matched: list[tuple[NoteEv, NoteEv]] = []
    g_rest: list[NoteEv] = []

    # pass 1: exact (onset, pitch, duration)
    for gn in g_notes:
        pn = _pop_first(p_pool, lambda x: x.key() == gn.key())
        if pn is not None:
            matched.append((gn, pn))
            c.correct += 1
            if gn.spelling != pn.spelling:
                c.spelling_only += 1
        else:
            g_rest.append(gn)

    # pass 2: same onset & duration -> pitch error (closest pitch first)
    left: list[NoteEv] = []
    for gn in g_rest:
        cands = [x for x in p_pool if x.offset == gn.offset and x.duration == gn.duration]
        if cands:
            pn = min(cands, key=lambda x: abs(x.midi - gn.midi))
            p_pool.remove(pn)
            matched.append((gn, pn))
            c.pitch += 1
            if (pn.midi - gn.midi) % 12 == 0:
                c.octave += 1
            errs.append(ErrorItem(part, gm.number, pm.number, "pitch", _fmt(gn), _fmt(pn)))
        else:
            left.append(gn)

    # pass 3: same onset & pitch -> duration error
    left2: list[NoteEv] = []
    for gn in left:
        pn = _pop_first(p_pool, lambda x: x.offset == gn.offset and x.midi == gn.midi)
        if pn is not None:
            matched.append((gn, pn))
            c.duration += 1
            errs.append(ErrorItem(part, gm.number, pm.number, "duration", _fmt(gn), _fmt(pn)))
        else:
            left2.append(gn)

    for gn in left2:
        c.missing += 1
        errs.append(ErrorItem(part, gm.number, pm.number, "missing", _fmt(gn), ""))
    for pn in p_pool:
        c.extra += 1
        errs.append(ErrorItem(part, gm.number, pm.number, "extra", "", _fmt(pn)))

    # ties and lyrics: judged on GT notes; a missing note also loses its tie/lyric
    matched_by_gt = {id(g): p for g, p in matched}
    for gn in g_notes:
        pn = matched_by_gt.get(id(gn))
        if gn.tie:
            c.gt_ties += 1
            if pn is None or pn.tie != gn.tie:
                c.tie_errors += 1
                errs.append(ErrorItem(part, gm.number, pm.number, "tie", f"{_fmt(gn)} tie={gn.tie}", f"tie={pn.tie if pn else '-'}"))
        if gn.lyric:
            c.gt_lyrics += 1
            if pn is None or pn.lyric != gn.lyric:
                c.lyric_errors += 1
                errs.append(ErrorItem(part, gm.number, pm.number, "lyric", gn.lyric, pn.lyric if pn else "-"))
    # a lyric invented on a matched note is also an error, unless that syllable is printed at the
    # same spot: text printed once for several voices and given to a voice that sings it (owner,
    # 2026-12-14: left out of the score for now; Mondlicht), or a later verse's syllable where
    # verse 1 has none (In the Bleak; the verse score judges it)
    for gn, pn in matched:
        if pn.lyric and not gn.lyric:
            if printed is not None and (gm.number, gn.offset, pn.lyric) in printed:
                c.lyric_copied += 1
                continue
            c.lyric_errors += 1
            errs.append(ErrorItem(part, gm.number, pm.number, "lyric", "-", pn.lyric))

    # rests: onset+duration set comparison
    gr = Counter((n.offset, n.duration) for n in gm.notes if n.is_rest)
    pr = Counter((n.offset, n.duration) for n in pm.notes if n.is_rest)
    c.gt_rests += sum(gr.values())
    c.rest_errors += sum((gr - pr).values()) + sum((pr - gr).values())

    # dynamics
    gd, pd = Counter(gm.dynamics), Counter(pm.dynamics)
    c.gt_dynamics += sum(gd.values())
    c.dynamic_errors += sum((gd - pd).values()) + sum((pd - gd).values())


def _count_unaligned(m: MeasureEv, part: str, c: Counts, errs: list[ErrorItem], side: str) -> None:
    pitched = m.pitched()
    if side == "gt":
        c.measures_missing += 1
        c.missing += len(pitched)
        c.gt_ties += sum(1 for n in pitched if n.tie)
        c.tie_errors += sum(1 for n in pitched if n.tie)
        c.gt_lyrics += sum(1 for n in pitched if n.lyric)
        c.lyric_errors += sum(1 for n in pitched if n.lyric)
        c.gt_rests += sum(1 for n in m.notes if n.is_rest)
        c.rest_errors += sum(1 for n in m.notes if n.is_rest)
        c.gt_dynamics += len(m.dynamics)
        c.dynamic_errors += len(m.dynamics)
        errs.append(ErrorItem(part, m.number, None, "measure_missing", f"{len(pitched)} notes", ""))
    else:
        c.measures_extra += 1
        c.extra += len(pitched)
        c.rest_errors += sum(1 for n in m.notes if n.is_rest)
        c.dynamic_errors += len(m.dynamics)
        errs.append(ErrorItem(part, None, m.number, "measure_extra", "", f"{len(pitched)} notes"))


def _signature_trace(ms: list[MeasureEv]) -> list[tuple[str | None, int | None]]:
    """Effective (time, key) per measure."""
    ts, ks, out = None, None, []
    for m in ms:
        ts = m.time_sig or ts
        ks = m.key_sig if m.key_sig is not None else ks
        out.append((ts, ks))
    return out


def _bar_len(time_sig: str | None) -> Fraction | None:
    if not time_sig or "/" not in time_sig:
        return None
    n, d = time_sig.split("/")
    return Fraction(4 * int(n), int(d))


def _content(m: MeasureEv) -> tuple[Fraction, Fraction] | None:
    """(first pitched onset, end of the last event) of a measure; None without pitched notes."""
    timed = [n for n in m.notes if not n.grace]
    pitched = [n for n in timed if not n.is_rest]
    if not pitched:
        return None
    return min(n.offset for n in pitched), max(n.offset + n.duration for n in timed)


def _shifted(m: MeasureEv, d: Fraction, drop_before: Fraction | None) -> MeasureEv:
    """Measure with rests before `drop_before` removed (all rests if None) and offsets moved by -d."""
    notes = [replace(n, offset=n.offset - d) for n in m.notes
             if not (n.is_rest and (drop_before is None or n.offset < drop_before))]
    return MeasureEv(m.number, m.time_sig, m.key_sig, notes, [(o - d, v) for o, v in m.dynamics])


def normalize_pickup(g: list[MeasureEv], p: list[MeasureEv]) -> tuple[list[MeasureEv], list[MeasureEv]]:
    """A pickup (anacrusis) may be notated as a short measure starting at 0 or as a full measure
    padded with rests in front; both mean the same music. If the GT's first measure is shorter
    than its time signature, drop the leading rests of both first measures and move the
    prediction's first measure by whichever candidate shift (none, same start, same end) agrees
    best with the GT. Shift 0 is always a candidate, so this never makes a prediction worse."""
    if not g or not p:
        return g, p
    bar = _bar_len(g[0].time_sig)
    timed = [n for n in g[0].notes if not n.grace]
    if bar is None or not timed or max(n.offset + n.duration for n in timed) >= bar:
        return g, p
    gc, pc = _content(g[0]), _content(p[0])
    g0 = _shifted(g[0], Fraction(0), gc[0] if gc else None)
    cands = [Fraction(0)]
    if gc and pc:
        cands += [pc[0] - gc[0], pc[1] - gc[1]]
    gb = Counter(n.key() for n in g0.notes)
    gr = Counter((n.offset, n.duration) for n in g0.notes)  # rhythm only: breaks ties on wrong pitches
    best = min((_shifted(p[0], d, pc[0] if pc else None) for d in dict.fromkeys(cands)),
               key=lambda m: (_symdiff(gb, Counter(n.key() for n in m.notes)),
                              _symdiff(gr, Counter((n.offset, n.duration) for n in m.notes))))
    return [g0, *g[1:]], [best, *p[1:]]


def merge_split_measures(ms: list[MeasureEv]) -> list[MeasureEv]:
    """Two neighbouring short measures that together fill exactly one bar are one measure, written
    in two pieces (In the Bleak: three beats at the end of a line, the fourth beat as the pickup of
    the next section; the owner counts them as one measure, 2026-12-14). Either side may write it
    either way, so both are merged before the comparison. The first measure (a pickup) is never
    merged."""
    out: list[MeasureEv] = []
    trace = _signature_trace(ms)
    i = 0
    while i < len(ms):
        m = ms[i]
        bar = _bar_len(trace[i][0])
        if 0 < i < len(ms) - 1 and bar is not None and _bar_len(trace[i + 1][0]) == bar:
            a, b = _filled(m), _filled(ms[i + 1])
            # the second piece carries the first one's number ("4b", see events): merged even when
            # a wrong note value keeps the two from adding up to one bar
            same_no = ms[i + 1].number == f"{m.number}b"
            if a and b and (same_no or (a < bar and b < bar and a + b == bar)):
                n = ms[i + 1]
                # the second piece ends the bar: placed from the end, so a wrong note value in the
                # first piece costs that note only, not the notes after it
                at = bar - b if b < bar else a
                out.append(MeasureEv(m.number, m.time_sig, m.key_sig if m.key_sig is not None else n.key_sig,
                                     m.notes + [replace(x, offset=x.offset + at) for x in n.notes],
                                     m.dynamics + [(o + at, v) for o, v in n.dynamics]))
                i += 2
                continue
        out.append(m)
        i += 1
    return out


def _filled(m: MeasureEv) -> Fraction:
    timed = [n for n in m.notes if not n.grace]
    return max((n.offset + n.duration for n in timed), default=Fraction(0))


def compare_part(g: PartEv, p: PartEv | None, pairs_out: list | None = None,
                 printed: set | None = None) -> tuple[Counts, list[ErrorItem]]:
    c, errs = Counts(), []
    if p is not None:
        gm, pm = normalize_pickup(g.measures, p.measures)
        g, p = PartEv(g.name, gm), PartEv(p.name, pm)
    c.gt_notes = sum(len(m.pitched()) for m in g.measures)
    c.gt_measures = len(g.measures)
    if p is None:
        for m in g.measures:
            _count_unaligned(m, g.name, c, errs, "gt")
        c.gt_sig_changes = sum(1 for m in g.measures if m.time_sig or m.key_sig is not None)
        c.sig_errors = c.gt_sig_changes
        return c, errs
    c.pred_notes = sum(len(m.pitched()) for m in p.measures)
    gtr, ptr = _signature_trace(g.measures), _signature_trace(p.measures)
    for gi, pi in align_measures(g.measures, p.measures):
        if pairs_out is not None:
            pairs_out.append((g.measures[gi].number if gi is not None else None,
                              p.measures[pi].number if pi is not None else None))
        if gi is not None and pi is not None:
            compare_measure(g.measures[gi], p.measures[pi], g.name, c, errs, printed)
        elif gi is not None:
            _count_unaligned(g.measures[gi], g.name, c, errs, "gt")
        else:
            _count_unaligned(p.measures[pi], g.name, c, errs, "pred")
        # signatures: wherever GT states a time/key signature, the prediction's
        # effective signature at the aligned measure must agree
        if gi is not None:
            gm = g.measures[gi]
            if gm.time_sig or gm.key_sig is not None:
                c.gt_sig_changes += 1
                if pi is None or gtr[gi] != ptr[pi]:
                    c.sig_errors += 1
                    errs.append(ErrorItem(g.name, gm.number, p.measures[pi].number if pi is not None else None,
                                          "signature", str(gtr[gi]), str(ptr[pi]) if pi is not None else "-"))
    return c, errs


def _part_sim(g: PartEv, p: PartEv) -> float:
    gp = Counter((i, n.key()) for i, m in enumerate(g.measures) for n in m.pitched())
    pp = Counter((i, n.key()) for i, m in enumerate(p.measures) for n in m.pitched())
    u = sum((gp | pp).values())
    return sum((gp & pp).values()) / u if u else 1.0


def match_parts(g: ScoreEv, p: ScoreEv) -> list[tuple[int, int | None]]:
    if len(g.parts) == len(p.parts):
        return [(i, i) for i in range(len(g.parts))]
    sims = sorted(
        ((_part_sim(gp, pp), gi, pi) for gi, gp in enumerate(g.parts) for pi, pp in enumerate(p.parts)),
        reverse=True,
    )
    used_g, used_p, pairs = set(), set(), {}
    for s, gi, pi in sims:
        if gi in used_g or pi in used_p:
            continue
        pairs[gi] = pi
        used_g.add(gi)
        used_p.add(pi)
    return [(gi, pairs.get(gi)) for gi in range(len(g.parts))]


def compare(gt: ScoreEv, pred: ScoreEv, pairs: list[tuple[int, int | None]] | None = None) -> Result:
    """pairs: (GT part index, prediction part index or None) if the caller already knows them."""
    total, per_part, all_errs, mapping = Counts(), {}, [], []
    alignment: dict = {}
    pairs = match_parts(gt, pred) if pairs is None else pairs
    gt = replace(gt, parts=[PartEv(p.name, merge_split_measures(p.measures)) for p in gt.parts])
    pred = replace(pred, parts=[PartEv(p.name, merge_split_measures(p.measures)) for p in pred.parts])
    # every syllable printed at a spot, in any part and any verse: a predicted first-verse syllable
    # found there is not invented (where verse 1 has none, the later verses are judged on their own)
    printed = {(m.number, n.offset, t) for p in gt.parts for m in p.measures for n in m.notes
               for t in (n.lyric, *n.other_lyrics) if t}
    used = set()
    for gi, pi in pairs:
        gpart = gt.parts[gi]
        ppart = pred.parts[pi] if pi is not None else None
        if pi is not None:
            used.add(pi)
        pairs_m: list = []
        c, errs = compare_part(gpart, ppart, pairs_m, printed)
        for e in errs:
            e.part_index = gi
        alignment[gi] = (pi, pairs_m)
        label = f"{gi + 1}:{gpart.name}"
        per_part[label] = c
        total.add(c)
        all_errs.extend(errs)
        mapping.append((label, f"{pi + 1}:{ppart.name}" if ppart else None))
    # predicted parts with no GT counterpart: everything is extra
    for pi, ppart in enumerate(pred.parts):
        if pi in used:
            continue
        c = Counts()
        for m in ppart.measures:
            _count_unaligned(m, ppart.name, c, all_errs, "pred")
        c.pred_notes = sum(len(m.pitched()) for m in ppart.measures)
        per_part[f"extra:{ppart.name}"] = c
        total.add(c)
    return Result(total, per_part, all_errs, mapping, alignment)


def evaluate_files(gt_path: str | Path, pred_path: str | Path, split: bool = True) -> Result:
    """split (default): divided voices are compared as lines of their own (scaneval.divisi). Parts
    are matched first; a matched pair gets as many extra lines as either side needs, so a divided
    spot one side missed costs the notes of that spot, not a whole line. split=False is the
    comparison as it was before 2026-12-12 (chords and second voices inside the part)."""
    from . import percussion, piano, slurs
    gs, ps = events.parse(gt_path), events.parse(pred_path)
    # percussion and piano parts are not voices: kept out of the note scoring, scored softly
    # (scaneval.percussion, scaneval.piano)
    gperc, pperc = percussion.split(gs), percussion.split(ps)
    gp, pp = piano.split(gs), piano.split(ps)
    try:  # before the voices are split into lines, which takes the slurs off
        slur_report = slurs.soft(gs, ps)
    except Exception as e:  # noqa: BLE001 - never let the extra numbers break the comparison
        slur_report = {"error": repr(e)}
    res = _evaluate_scores(gs, ps, split)
    res.slurs = slur_report
    pairs = res.alignment.get(0, (None, []))[1]
    try:
        res.piano = piano.soft(gp, pp, pairs)
    except Exception as e:  # noqa: BLE001 - never let the extra numbers break the comparison
        res.piano = {"error": repr(e)}
    if gperc:
        try:
            res.percussion = percussion.soft(Path(gt_path).read_text(), Path(pred_path).read_text(), pairs)
        except Exception as e:  # noqa: BLE001
            res.percussion = {"error": repr(e)}
    return res


def _evaluate_scores(gs, ps, split: bool) -> Result:
    if not split:
        return compare(events.extract(gs), events.extract(ps))
    from . import divisi
    pairs = match_parts(events.extract(gs), events.extract(ps))
    ng, np_ = divisi.needs(gs), divisi.needs(ps)
    if len(gs.parts) != len(ps.parts):
        # one side writes two voices on one staff (In the Bleak: S/A and T/B), the other one line
        # per voice: if both come to the same number of lines, the lines are matched directly.
        # The voices on such a staff are different singers: each keeps its own rests (Lot Like
        # Christmas m17: the alto rests while the soprano sings; split as divisi, the alto line took
        # the soprano's notes there and the reading's alto rests counted as 15 missing notes).
        gs2, lay_g = divisi.split(gs, ng)
        ps2, lay_p = divisi.split(ps, np_)
        if len(lay_g) == len(lay_p):
            gs2, lay_g = divisi.split(gs, ng, own_rests=True)
            ps2, lay_p = divisi.split(ps, np_, own_rests=True)
            gev, pev = events.extract(gs2), events.extract(ps2)
            line_pairs = match_parts(gev, pev)
            res = compare(gev, pev, line_pairs)
            res.gt_ev, res.pred_ev, res.pred_layout = gev, pev, lay_p
            # parts as the lines paired them (several prediction parts can belong to one GT part)
            part_pairs = list(dict.fromkeys((lay_g[g][0], lay_p[p][0]) for g, p in line_pairs if p is not None))
            res.structure = _structure_or_none(gs, ps, part_pairs, res)
            return res
    eg = {gi: max(ng.get(gi, 0), np_.get(pi, 0) if pi is not None else 0) for gi, pi in pairs}
    ep = dict(np_)
    ep.update({pi: eg[gi] for gi, pi in pairs if pi is not None})
    gs2, lay_g = divisi.split(gs, eg)
    ps2, lay_p = divisi.split(ps, ep)
    of = dict(pairs)
    where = {key: i for i, key in enumerate(lay_p)}
    explicit = [(i, where.get((of[gi], line)) if of.get(gi) is not None else None) for i, (gi, line) in enumerate(lay_g)]
    gev, pev = events.extract(gs2), events.extract(ps2)
    res = compare(gev, pev, explicit)
    res.gt_ev, res.pred_ev, res.pred_layout = gev, pev, lay_p
    res.structure = _structure_or_none(gs, ps, pairs, res)
    return res


def _structure_or_none(gs, ps, pairs, res) -> dict:
    try:
        mmap = {g: p for g, p in res.alignment.get(0, (None, []))[1] if g is not None and p is not None}
        return structure_metrics(gs, ps, pairs, mmap)
    except Exception as e:  # never let the extra numbers break the comparison
        return {"verse_accuracy": None, "structure_accuracy": None, "order_accuracy": None,
                "counts": {"error": repr(e)}}


def structure_metrics(gs, ps, pairs: list[tuple[int, int | None]], mmap: dict[str, str]) -> dict:
    """What the plain note comparison does not see: verses 2 and up, repeat signs, ending brackets and
    jump marks, and the order of performance they give. Measures are matched as the note comparison
    aligned them (first part); parts as match_parts paired them.

    - verse_accuracy: syllables of verse 2 and up under a note that has a first-verse syllable too
      (text, normalized as lyrics are), 1 - (wrong + missing + extra) / syllables in the ground
      truth; None if it has none.
    - structure_accuracy: the same over the items "repeat start at m", "repeat end (n passes) at m",
      "measure m under ending k", "mark at m"; None if the ground truth has none.
    - order_accuracy: the measure sequence when sung (scaneval.structure.play_order), ground truth
      against prediction mapped onto ground-truth measure numbers, 1 - (unmatched on either side) /
      length; None where both sides are sung straight through.
    """
    import difflib

    import music21 as m21

    from . import structure as st

    inv = {p: g for g, p in mmap.items()}

    def nums(score):
        return [str(m.number) for m in score.parts[0].getElementsByClass(m21.stream.Measure)] if score.parts else []

    gnums, pnums = nums(gs), nums(ps)
    pmapped = [inv.get(n, f"?{n}") for n in pnums]

    def items(bars, numbers):
        out = set()
        for b, n in zip(bars, numbers):
            if b.repeat_start:
                out.add((n, "repeat-start"))
            if b.repeat_end:
                out.add((n, f"repeat-end={b.repeat_end}"))
            out |= {(n, f"ending={e}") for e in b.ending}
            out |= {(n, mk) for mk in b.marks}
        return out

    gb, pb = st.bars(gs), st.bars(ps)
    gi_, pi_ = items(gb, gnums), items(pb, pmapped)
    s_err = len(gi_ - pi_) + len(pi_ - gi_)

    gorder = [gnums[i] for i in st.play_order(gb)]
    porder = [pmapped[i] for i in st.play_order(pb)]
    straight = gorder == gnums and porder == pmapped
    sm = difflib.SequenceMatcher(None, gorder, porder, autojunk=False)
    matched = sum(b.size for b in sm.get_matching_blocks())
    o_err = (len(gorder) - matched) + (len(porder) - matched)

    def later(score, part_of, num_of):
        vmap = st.verse_numbers(score)
        out: dict = {}
        for pi, p in enumerate(score.parts):
            gi = part_of(pi)
            for m in p.getElementsByClass(m21.stream.Measure):
                n = num_of(str(m.number))
                for note in m.recurse().notes:
                    if note.duration.isGrace:
                        continue
                    off = Fraction(note.getOffsetInHierarchy(m)).limit_denominator(960)
                    # the lowest line on a note is its first-verse text (as events reads it, also the
                    # text of a lower voice printed as a second line); the lines below it are verses
                    lys = sorted((ly for ly in note.lyrics if ly.text), key=lambda ly: ly.number or 1)
                    for ly in lys[1:]:
                        v = vmap.get(ly.number or 1)
                        if v and v >= 2:
                            out.setdefault((gi, n, off, v), set()).add(events.norm_lyric(ly.text))
        return out

    part_inv = {p: g for g, p in pairs if p is not None}
    gl = later(gs, lambda i: i, lambda n: n)
    pl = later(ps, lambda i: part_inv.get(i, f"?{i}"), lambda n: inv.get(n, f"?{n}"))
    # text printed under another part at the same spot and given to this part too: not counted
    # (owner, 2026-12-14, as for the first verse; see compare_measure)
    printed: dict = {}
    for (gi, n, off, v), texts in gl.items():
        printed.setdefault((n, off, v), set()).update(texts)
    wrong = missing = extra = 0
    for k in gl.keys() | pl.keys():
        g, p = gl.get(k, set()), pl.get(k, set())
        if not g:
            p = p - printed.get(k[1:], set())
        dg, dp = len(g - p), len(p - g)
        w = min(dg, dp)
        wrong, missing, extra = wrong + w, missing + dg - w, extra + dp - w
    n_later = sum(len(v) for v in gl.values())
    return {
        "verse_accuracy": _acc(wrong + missing + extra, n_later) if n_later else None,
        "structure_accuracy": _acc(s_err, len(gi_)) if gi_ else None,
        "order_accuracy": None if straight else _acc(o_err, len(gorder)),
        "counts": {"gt_later_syllables": n_later, "later_wrong": wrong, "later_missing": missing,
                   "later_extra": extra, "gt_structure_items": len(gi_), "structure_missing": len(gi_ - pi_),
                   "structure_extra": len(pi_ - gi_), "gt_sung_measures": len(gorder),
                   "pred_sung_measures": len(porder)},
    }


def wilson_interval(errors: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95 % CI for accuracy (1 - error rate)."""
    if n == 0:
        return (0.0, 1.0)
    p = min(1.0, errors / n)
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / denom
    return (max(0.0, 1 - (centre + half)), min(1.0, 1 - (centre - half)))


def musicdiff_omr_ned(gt_path: str | Path, pred_path: str | Path) -> float | None:
    """Optional second opinion: musicdiff's OMR-NED (0 = identical). Slow on big scores."""
    try:
        import musicdiff
        from musicdiff import DetailLevel

        s1, s2 = events.parse(gt_path), events.parse(pred_path)
        a1 = musicdiff.AnnScore(s1, DetailLevel.Default)
        a2 = musicdiff.AnnScore(s2, DetailLevel.Default)
        ops, cost = musicdiff.Comparison.annotated_scores_diff(a1, a2)
        total = a1.notation_size() + a2.notation_size()
        return cost / total if total else 0.0
    except Exception as e:  # pragma: no cover
        print(f"musicdiff failed: {e!r}")
        return None
