from fractions import Fraction

import pytest

from scaneval import evaluate, events, manifest, scoretext


@pytest.mark.parametrize("pid", ["nachtigall", "we-will-rock-you", "der-affe"])
def test_gt_roundtrip_is_lossless(pid, tmp_path):
    gt = manifest.ROOT / "benchmark" / "gt" / f"{pid}.musicxml"
    if not gt.exists():  # the scores are not in the repository, see eval/scan/README.md
        pytest.skip("ground truth not available (set SCANEVAL_DATA)")
    txt = scoretext.from_score(events.parse(gt))
    rep = scoretext.to_musicxml(txt, tmp_path / "rt.musicxml")
    assert not rep.bad_tokens
    s = evaluate.evaluate_files(gt, tmp_path / "rt.musicxml").summary()
    assert s["note_accuracy"] == 1.0 and s["lyric_accuracy"] == 1.0


@pytest.mark.parametrize("tok,ql", [("4", 1), ("8.", Fraction(3, 4)), ("8t", Fraction(1, 3)), ("2..", Fraction(7, 2)),
                                    ("q=5/4", Fraction(5, 4)), ("16", Fraction(1, 4))])
def test_durations(tok, ql):
    assert scoretext.parse_duration(tok) == ql
    assert scoretext.parse_duration(scoretext.fmt_duration(Fraction(ql))) == ql


def test_parser_is_tolerant_and_reports():
    txt = """Some chatter before
```scoretext
PARTS: S=Soprano; A=Alto
m1 key=-1 time=3/4 | S: C5/4"Hal-" D5/4"le-" E5/4~ | A: A4/2.
m2 | S: E5/4 XYZ F5/2"lu" | A: [F4 A4]/2 r/4
m3 | S: R
```
trailing text"""
    score, rep = scoretext.parse(txt)
    ev = events.extract(score)
    assert [p.name for p in ev.parts] == ["Soprano", "Alto"]
    assert len(ev.parts[0].measures) == 3 and len(ev.parts[1].measures) == 3  # missing A in m3 -> bar rest
    assert any("XYZ" in b for b in rep.bad_tokens)
    s1 = ev.parts[0].measures[0].notes
    assert s1[2].tie == "start" and ev.parts[0].measures[1].notes[0].tie == "stop"
    assert s1[0].lyric == "hal"
    assert ev.parts[0].measures[0].time_sig == "3/4" and ev.parts[0].measures[0].key_sig == -1


@pytest.mark.parametrize("pid", [p["id"] for p in manifest.load()["pieces"]])
def test_gt_roundtrip_written_accidentals(pid, tmp_path):
    gt = manifest.ROOT / "benchmark" / "gt" / f"{pid}.musicxml"
    if not gt.exists():  # the scores are not in the repository, see eval/scan/README.md
        pytest.skip("ground truth not available (set SCANEVAL_DATA)")
    txt = scoretext.from_score(events.parse(gt), pitch_mode="written")
    rep = scoretext.to_musicxml(txt, tmp_path / "rt.musicxml", pitch_mode="written")
    assert not rep.bad_tokens
    s = evaluate.evaluate_files(gt, tmp_path / "rt.musicxml").summary()
    assert s["note_accuracy"] == 1.0


def _midis(txt, mode="written"):
    score, _ = scoretext.parse(txt, mode)
    return [[n.midi for n in m.notes] for m in events.extract(score).parts[0].measures]


def test_written_mode_rules():
    # key -4 (Ab major): E line is Eb; natural lasts to the barline; next measure back to key
    assert _midis("PARTS: S=S\nm1 key=-4 time=3/4 | S: E4/4 En4/4 E4/4\nm2 | S: E4/2.") == [[63, 64, 64], [63]]
    # accidental only for its octave
    assert _midis("PARTS: S=S\nm1 key=0 time=2/4 | S: F#4/4 F5/4") == [[66, 77]]
    # tie carries the accidental across the barline, then the key applies again
    assert _midis("PARTS: S=S\nm1 key=0 time=2/4 | S: C4/4 C#4/4~\nm2 | S: C4/4 C4/4") == [[60, 61], [61, 60]]
    # absolute mode ignores the key signature
    assert _midis("PARTS: S=S\nm1 key=-4 time=1/4 | S: E4/4", "absolute") == [[64]]
