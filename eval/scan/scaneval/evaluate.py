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


def compare_measure(gm: MeasureEv, pm: MeasureEv, part: str, c: Counts, errs: list[ErrorItem]) -> None:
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
    # a lyric invented on a matched note is also an error
    for gn, pn in matched:
        if pn.lyric and not gn.lyric:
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


def compare_part(g: PartEv, p: PartEv | None, pairs_out: list | None = None) -> tuple[Counts, list[ErrorItem]]:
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
            compare_measure(g.measures[gi], p.measures[pi], g.name, c, errs)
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
    used = set()
    for gi, pi in pairs:
        gpart = gt.parts[gi]
        ppart = pred.parts[pi] if pi is not None else None
        if pi is not None:
            used.add(pi)
        pairs_m: list = []
        c, errs = compare_part(gpart, ppart, pairs_m)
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
    if not split:
        return compare(events.extract(gt_path), events.extract(pred_path))
    from . import divisi
    gs, ps = events.parse(gt_path), events.parse(pred_path)
    pairs = match_parts(events.extract(gs), events.extract(ps))
    ng, np_ = divisi.needs(gs), divisi.needs(ps)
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
    return res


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
