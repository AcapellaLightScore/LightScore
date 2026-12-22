from fractions import Fraction

import pytest

from scaneval import percussion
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
    score = events.parse(gt)
    percussion.split(score)  # ScoreText holds pitches only; percussion is scored on its own
    txt = scoretext.from_score(score, pitch_mode="written")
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


# ---------------------------------------------------------------- MusicXML output (musicxml-v2)

def _written(text, tmp_path):
    out = tmp_path / "out.musicxml"
    rep = scoretext.to_musicxml(text, out, pitch_mode="written")
    return out.read_text(), rep


_PICKUP = """PARTS: S=Soprano; T=Tenor; B=Bass
CLEFS: S=treble; T=treble8
m1 key=-4 time=4/4 | S: Ab4/8"Is" G4/8"this" Ab4/8"the" Eb5/8~"real" | T: R | B: C3/2
m2 | S: Eb5/1 | T: C4/1"ah" | B: C3/1
m3 | S: C5/4"fan-" D5/4"ta-" Eb5/4"sy" r/4 | T: C4/1 | B: C3/1
m4 | S: Eb5/2 | T: C4/2 | B: C3/2
"""


def test_clefs_from_the_clefs_line_and_from_the_notes(tmp_path):
    import re
    xml, _ = _written(_PICKUP, tmp_path)
    clefs = [re.sub(r"\s+", "", c) for c in re.findall(r"<clef>.*?</clef>", xml, re.S)]
    assert clefs == ["<clef><sign>G</sign><line>2</line></clef>",
                     "<clef><sign>G</sign><line>2</line><clef-octave-change>-1</clef-octave-change></clef>",
                     "<clef><sign>F</sign><line>4</line></clef>"]  # bass: not in CLEFS, chosen from its notes


def test_pickup_and_last_bar_keep_their_length(tmp_path):
    xml, rep = _written(_PICKUP, tmp_path)
    assert 'print-object="no"' not in xml  # no hidden rests padding the pickup or the last bar
    sc, _ = scoretext.parse(_PICKUP, "written")
    first = [p.getElementsByClass("Measure").first() for p in sc.parts]
    assert [m.paddingLeft for m in first] == [2.0, 2.0, 2.0]
    assert [m.duration.quarterLength for m in first] == [2.0, 2.0, 2.0]  # the tenor's bar rest shrinks
    assert [p.getElementsByClass("Measure").last().paddingRight for p in sc.parts] == [2.0, 2.0, 2.0]
    assert any(d.startswith("m1 S") for d in rep.duration_mismatches)  # still reported to the checks


def test_short_first_bar_in_one_part_only_is_not_a_pickup(tmp_path):
    text = _PICKUP.replace("| B: C3/2\nm2", "| B: C3/1\nm2", 1)
    sc, _ = scoretext.parse(text, "written")
    assert all(p.getElementsByClass("Measure").first().paddingLeft == 0 for p in sc.parts)


def test_syllables_begin_middle_end_single_across_measures(tmp_path):
    import re
    text = """PARTS: S=Soprano
m1 time=4/4 | S: C5/4"Nach-" D5/4"ti-" E5/2
m2 | S: F5/2"gall" G5/2"singt"
"""
    xml, _ = _written(text, tmp_path)
    assert re.findall(r"<syllabic>(\w+)</syllabic>\s*<text>([^<]*)", xml) == [
        ("begin", "Nach"), ("middle", "ti"), ("end", "gall"), ("single", "singt")]


def test_gt_roundtrip_writes_the_clefs(tmp_path):
    gt = manifest.ROOT / "benchmark" / "gt" / "love-of-my-life.musicxml"
    if not gt.exists():
        pytest.skip("ground truth not available (set SCANEVAL_DATA)")
    score = events.parse(gt)
    percussion.split(score)  # ScoreText holds pitches only; percussion is scored on its own
    txt = scoretext.from_score(score, pitch_mode="written")
    assert txt.splitlines()[1] == "CLEFS: P1=treble8; P2=treble8; P3=bass; P4=bass"


def test_implausible_accidentals_flat_on_sharp_note_becomes_natural():
    # harness-v24 R1: key of three sharps (C# G#), the model wrote Cb / Gb where naturals are printed
    text = 'm68 key=3 | T: C4/4 Cb4/4 C4/4 B3/4 | B: A2/4 Gb3/4 G3/2'
    out, notes, k = scoretext.implausible_accidentals(text)
    assert out == 'm68 key=3 | T: C4/4 Cn4/4 C4/4 B3/4 | B: A2/4 Gn3/4 G3/2'
    assert len(notes) == 2 and k == 3


def test_implausible_accidentals_double_sign_becomes_single_and_lyrics_stay():
    text = 'm64 key=-4 | A: F4/4"Bb4" Fbb4/4~ [C4 E##4]/2"la-"\nm65 | A: gDb4/8 D4/4.'
    out, notes, _ = scoretext.implausible_accidentals(text)
    assert out == 'm64 key=-4 | A: F4/4"Bb4" Fb4/4~ [C4 E#4]/2"la-"\nm65 | A: gDb4/8 D4/4.'
    assert len(notes) == 2


def test_implausible_accidentals_leave_plausible_signs_alone():
    # a flat on a note the key leaves natural, a sharp on a flattened note (kept: real in Bohemian
    # Rhapsody), a natural, and the key carried over from the previous system
    text = 'm9 | S: Fb4/4 Bb4/4 E#4/4 Fn4/4'
    out, notes, _ = scoretext.implausible_accidentals(text, fifths=-1)
    assert out == text and notes == []
    out, notes, _ = scoretext.implausible_accidentals('m10 | S: Fb4/4 Cb5/2.', fifths=2)
    assert out == 'm10 | S: Fn4/4 Cn5/2.' and len(notes) == 2
