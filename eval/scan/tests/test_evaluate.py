import zlib
from dataclasses import asdict
from functools import lru_cache

import pytest

from scaneval import evaluate, events, manifest
from scaneval.perturb import perturb

PIECES = [p["id"] for p in manifest.load()["pieces"]]


@lru_cache(maxsize=None)
def gt(pid: str):
    path = manifest.ROOT / "benchmark" / "gt" / f"{pid}.musicxml"
    if not path.exists():  # the scores are not in the repository, see eval/scan/README.md
        pytest.skip("ground truth not available (set SCANEVAL_DATA)")
    return events.extract(path)


@pytest.mark.parametrize("pid", PIECES)
def test_identity_is_perfect(pid):
    r = evaluate.compare(gt(pid), gt(pid))
    assert r.counts.note_errors == 0
    assert r.summary()["note_accuracy"] == 1.0
    assert r.counts.lyric_errors == 0 and r.counts.sig_errors == 0


PLANS = [
    {"pitch": 5},
    {"duration": 5},
    {"delete": 4, "insert": 3},
    {"lyric": 6},
    {"drop_measure": 1},
    {"dup_measure": 1},
    {"pitch": 3, "duration": 2, "delete": 2, "insert": 2, "lyric": 3, "drop_measure": 1, "dup_measure": 1},
]


@pytest.mark.parametrize("pid", PIECES)
@pytest.mark.parametrize("plan", PLANS, ids=lambda p: "+".join(f"{k}{v}" for k, v in p.items()))
def test_injected_errors_are_counted_exactly(pid, plan):
    pred, exp = perturb(gt(pid), plan, seed=zlib.crc32(pid.encode()))
    c = evaluate.compare(gt(pid), pred).counts
    got = {k: getattr(c, k) for k in asdict(exp)}
    assert got == asdict(exp)


def test_voice_vs_chord_notation_is_equivalent():
    """Two voices on one staff and the same notes as a chord must score 100 %."""
    import music21 as m21

    def build(as_chord: bool):
        s = m21.stream.Score()
        p = m21.stream.Part()
        m = m21.stream.Measure(number=1)
        m.timeSignature = m21.meter.TimeSignature("4/4")
        if as_chord:
            m.append(m21.chord.Chord(["E4", "C4"], quarterLength=4))
        else:
            v1, v2 = m21.stream.Voice(), m21.stream.Voice()
            v1.append(m21.note.Note("E4", quarterLength=4))
            v2.append(m21.note.Note("C4", quarterLength=4))
            m.insert(0, v1)
            m.insert(0, v2)
        p.append(m)
        s.insert(0, p)
        return events.extract(s)

    r = evaluate.compare(build(False), build(True))
    assert r.counts.note_errors == 0 and r.counts.correct == 2


def test_failed_run_counts_everything_missing():
    g = gt("nachtigall")
    c = evaluate.compare(g, events.ScoreEv("", "", [])).counts
    assert c.missing == g.n_notes and c.note_errors == g.n_notes


def test_wilson_handles_more_errors_than_notes():
    lo, hi = evaluate.wilson_interval(500, 400)
    assert lo == 0.0 and 0.0 <= hi <= 1.0


def _one_part(first_measure: str, second: str = "C5/4 B4/8"):
    from scaneval import scoretext

    score, _ = scoretext.parse(f"PARTS: S=Soprano\nm1 key=0 time=3/8 | S: {first_measure}\nm2 | S: {second}\n")
    return events.extract(score)


def test_pickup_padded_with_rests_equals_short_pickup_measure():
    """An anacrusis written as a short measure and the same one padded with rests are identical."""
    c = evaluate.compare(_one_part('E4/8"Die"'), _one_part('r/4 E4/8"Die"')).counts
    assert c.note_errors == 0 and c.rest_errors == 0 and c.lyric_errors == 0 and c.correct == 3


def test_pickup_errors_still_count():
    c = evaluate.compare(_one_part("E4/8"), _one_part("r/4 F4/8")).counts
    assert (c.pitch, c.missing, c.extra) == (1, 0, 0)
    c = evaluate.compare(_one_part("E4/8"), _one_part("r/4 r/8")).counts
    assert (c.missing, c.extra) == (1, 0)


def test_full_first_measure_is_not_treated_as_pickup():
    """Without a pickup in the GT, a prediction that starts late is still wrong."""
    c = evaluate.compare(_one_part("E4/4 F4/8"), _one_part("r/8 E4/4")).counts
    assert c.note_errors > 0


def test_marked_metrics_split_notes_and_errors_by_marked_spots():
    from fractions import Fraction as F
    from scaneval import evaluate, marking
    from scaneval.events import MeasureEv, NoteEv, PartEv, ScoreEv

    def part(name, pitches):  # one quarter note per measure
        return PartEv(name, [MeasureEv(str(i + 1), "1/4" if i == 0 else None, 0 if i == 0 else None,
                                       [NoteEv(F(0), p, "", F(1), "", "")]) for i, p in enumerate(pitches)])
    gt = ScoreEv("", "", [part("S", [60, 62, 64, 65]), part("B", [48, 50, 52, 53])])
    pred = ScoreEv("", "", [part("S", [60, 62, 65, 65]), part("B", [48, 51, 52, 53])])  # S m3 and B m2 wrong
    res = evaluate.compare(gt, pred)
    m = marking.marked_metrics(gt, pred, res, [{"first": 3, "last": 3, "part": 0}])
    assert (m["notes_marked"], m["errors_marked"], m["errors_unmarked"]) == (1, 1, 1)
    assert m["marked_share"] == 1 / 8 and abs(m["accuracy_unmarked"] - 6 / 7) < 1e-9
    m = marking.marked_metrics(gt, pred, res, [{"first": 2, "last": 3, "part": None}])
    assert m["errors_unmarked"] == 0 and m["marked_share"] == 0.5 and m["accuracy_unmarked"] == 1.0


def test_marked_metrics_follow_the_alignment_and_book_every_note_error():
    from fractions import Fraction as F
    from scaneval import evaluate, marking
    from scaneval.events import MeasureEv, NoteEv, PartEv, ScoreEv

    def part(name, pitches, first=1):
        return PartEv(name, [MeasureEv(str(i + first), "1/4" if i == 0 else None, 0 if i == 0 else None,
                                       [NoteEv(F(0), p, "", F(1), "", "")]) for i, p in enumerate(pitches)])
    # two GT parts with the same name; the prediction lacks the last measure and has one wrong note
    gt = ScoreEv("", "", [part("T", [60, 62, 64, 65, 67]), part("T", [48, 50, 52, 53, 55])])
    pred = ScoreEv("", "", [part("T", [60, 62, 64, 65]), part("T", [48, 51, 52, 53])])
    res = evaluate.compare(gt, pred)
    m = marking.marked_metrics(gt, pred, res, [{"first": 2, "last": 2, "part": 1}])
    assert m["consistent"] and res.counts.note_errors == 3
    assert (m["notes_marked"], m["errors_marked"], m["errors_unmarked"]) == (1, 1, 2)
