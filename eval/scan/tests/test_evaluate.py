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


def _bars(name, bars, ts="4/4"):
    """bars: list of measures, each a list of (offset, midi or None, duration, lyric)"""
    from fractions import Fraction as F
    from scaneval.events import MeasureEv, NoteEv, PartEv
    return PartEv(name, [MeasureEv(str(i), ts if i == 0 else None, 0 if i == 0 else None,
                                   [NoteEv(F(o), m, "", F(d), "", ly) for o, m, d, ly in notes])
                         for i, notes in enumerate(bars)])


def test_a_measure_written_in_two_pieces_matches_the_whole_measure():
    # owner 2026-12-14 (In the Bleak): three beats at a line end + the fourth beat are one measure
    from scaneval.events import ScoreEv
    pickup, full = [(0, 60, 1, "")], [(0, 62, 1, ""), (1, 64, 1, ""), (2, 65, 1, ""), (3, 67, 1, "")]
    split = [[(0, 69, 1, ""), (1, 67, 1, ""), (2, 65, 1, "")], [(0, 64, 1, "")]]
    whole = [[(0, 69, 1, ""), (1, 67, 1, ""), (2, 65, 1, ""), (3, 64, 1, "")]]
    gt = ScoreEv("", "", [_bars("S", [pickup, full] + split + [full])])
    pred = ScoreEv("", "", [_bars("S", [pickup, full] + whole + [full])])
    c = evaluate.compare(gt, pred).counts
    assert c.note_errors == 0 and c.measures_missing == 0
    assert evaluate.compare(pred, gt).counts.note_errors == 0  # either side may be the split one


def test_short_measures_that_do_not_add_up_to_a_bar_stay_apart():
    from scaneval.events import ScoreEv
    full = [(0, 62, 4, "")]
    gt = ScoreEv("", "", [_bars("S", [full, [(0, 60, 3, "")], [(0, 60, 2, "")], full])])
    assert len(evaluate.merge_split_measures(gt.parts[0].measures)) == 4


def test_text_printed_in_another_part_is_not_an_error_invented_text_is():
    # owner 2026-12-14: text printed once (under S) and given by the reading to B as well is left out
    from scaneval.events import ScoreEv
    gt = ScoreEv("", "", [_bars("S", [[(0, 72, 2, "la"), (2, 74, 2, "lu")]]),
                          _bars("B", [[(0, 48, 2, ""), (2, 50, 2, "")]])])
    pred = ScoreEv("", "", [_bars("S", [[(0, 72, 2, "la"), (2, 74, 2, "lu")]]),
                            _bars("B", [[(0, 48, 2, "la"), (2, 50, 2, "xy")]])])
    c = evaluate.compare(gt, pred).counts
    assert (c.lyric_copied, c.lyric_errors, c.gt_lyrics) == (1, 1, 2)


def test_verse_numbers_and_rest_signs_in_the_text_line_are_not_lyrics():
    # In the Bleak's ground truth: "2. Our", and a rest sign where verse 1 has no syllable
    assert [events.norm_lyric(t) for t in ["1. \U0001D13D", "2. Our", "don't", "1."]] == ["", "our", "dont", ""]
    assert events.norm_lyric("fill´d,") == events.norm_lyric("fill'd") == "filld"  # If Music types ´


def test_excluded_photos_stay_out_of_the_manifest_entry():
    p = {"photos_excluded": "another edition", "inputs": {"pdf": "x.pdf", "photos": {"kind": "images", "files": ["a.jpg"]}, "photo_pages": 1}}
    manifest.exclude_photos(p)
    assert p["inputs"]["photos"] is None and "photo_pages" not in p["inputs"] and p["inputs"]["pdf"] == "x.pdf"


def test_two_voices_per_staff_against_one_part_per_voice_are_matched_line_by_line(tmp_path):
    # In the Bleak: the GT writes S/A on one staff, the reading S and A as parts of their own
    import music21 as m21

    def score(parts):
        s = m21.stream.Score()
        for voices in parts:
            p = m21.stream.Part()
            m = m21.stream.Measure(number=1)
            m.append(m21.meter.TimeSignature("4/4"))
            if len(voices) == 1:
                for x in voices[0]:
                    m.append(m21.note.Note(x, quarterLength=1))
            else:
                for i, vs in enumerate(voices):
                    v = m21.stream.Voice(id=str(i + 1))
                    for x in vs:
                        v.append(m21.note.Note(x, quarterLength=1))
                    m.insert(0, v)
            p.append(m)
            s.insert(0, p)
        return s
    sop, alt = ["C5", "D5", "E5", "F5"], ["A4", "B4", "C5", "D5"]
    gt, pred = tmp_path / "gt.musicxml", tmp_path / "pred.musicxml"
    score([[sop, alt]]).write("musicxml", gt)
    score([[sop], [alt]]).write("musicxml", pred)
    r = evaluate.evaluate_files(gt, pred)
    assert r.counts.gt_notes == 8 and r.counts.note_errors == 0


def test_notes_the_page_does_not_show_are_not_compared(tmp_path):
    """Daft Punk's GT carries playback notes with notehead none: written-out falls, bass octave
    doublings, a lower alto line in a chord. A reading of the page cannot see them (2026-12-18)."""
    from scaneval import evaluate

    def score(extra_chord: str, extra_voice: str) -> str:
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1"><part-list><score-part id="P1"><part-name>Alto</part-name></score-part></part-list>
<part id="P1"><measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>
<clef><sign>G</sign><line>2</line></clef></attributes>
{extra_chord}<note><pitch><step>D</step><octave>4</octave></pitch><duration>2</duration><voice>1</voice><type>half</type></note>
<note><pitch><step>E</step><octave>4</octave></pitch><duration>2</duration><voice>1</voice><type>half</type></note>
<backup><duration>4</duration></backup>{extra_voice}</measure></part></score-partwise>"""
    hidden_chord = ('<note><pitch><step>B</step><octave>3</octave></pitch><duration>2</duration><voice>1</voice>'
                    '<type size="cue">half</type><notehead>none</notehead></note>')  # the printed D4 is its <chord/>
    gt_xml = score(hidden_chord, '<note><pitch><step>D</step><octave>3</octave></pitch><duration>4</duration>'
                                 '<voice>2</voice><type size="cue">whole</type><notehead>none</notehead></note>')
    gt_xml = gt_xml.replace('<note><pitch><step>D</step><octave>4</octave>', '<note><chord/><pitch><step>D</step><octave>4</octave>', 1)
    pred_xml = score("", "")
    (tmp_path / "gt.musicxml").write_text(gt_xml)
    (tmp_path / "pred.musicxml").write_text(pred_xml)
    r = evaluate.evaluate_files(tmp_path / "gt.musicxml", tmp_path / "pred.musicxml")
    assert r.counts.gt_notes == 2 and r.counts.note_errors == 0
