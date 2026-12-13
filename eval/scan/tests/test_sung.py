"""The sung output: syllables on every sung note, slurs and extender lines over melismas."""
import re
import xml.etree.ElementTree as ET

import pytest

from scaneval import manifest, scoretext, sung


def _xml(text, tmp_path):
    out = tmp_path / "p.musicxml"
    scoretext.to_musicxml(text, out, pitch_mode="written")
    return out.read_text()


def _sing(text, tmp_path):
    return sung.sing(_xml(text, tmp_path))


def _lines(xml):
    """Per part: [(pitch step or 'r', first-verse text or None, extend type or None, slur types)]."""
    out = []
    for part in ET.fromstring(xml).findall("part"):
        notes = []
        for n in part.iter("note"):
            ly = sung._verse1(n)
            text = "".join(x.text or "" for x in ly.findall("text")) if ly is not None else None
            ext = ly.find("extend").get("type") if ly is not None and ly.find("extend") is not None else None
            notes.append((n.findtext("pitch/step") or "r", text or None, ext,
                          tuple(s.get("type") for s in n.findall("notations/slur"))))
        out.append(notes)
    return out


def _syllabic(xml, part):
    out = []
    for n in ET.fromstring(xml).findall("part")[part].iter("note"):
        ly = sung._verse1(n)
        if ly is not None and ly.find("text") is not None:
            out.append((ly.findtext("syllabic"), ly.findtext("text")))
    return out


def test_melisma_gets_slur_and_extender(tmp_path):
    xml, rep = _sing('PARTS: S=Soprano\nm1 time=4/4 | S: C5/4"la" D5/4 E5/2\n', tmp_path)
    (s,) = _lines(xml)
    assert s[0] == ("C", "la", "start", ("start",))
    assert s[1] == ("D", None, None, ())
    assert s[2] == ("E", None, "stop", ("stop",))
    assert (rep.melisma_notes, rep.slurs_added, rep.extenders_added, rep.unresolved) == (2, 1, 1, 0)


def test_tied_syllable_gets_extender_only(tmp_path):
    xml, rep = _sing('PARTS: S=Soprano\nm1 time=4/4 | S: C5/2~"sun" C5/2\n', tmp_path)
    (s,) = _lines(xml)
    assert s[0][1:] == ("sun", "start", ())
    assert s[1][2] == "stop"
    assert (rep.slurs_added, rep.extenders_added) == (0, 1)


def test_melisma_inside_a_word_has_no_extender(tmp_path):
    xml, rep = _sing('PARTS: S=Soprano\nm1 time=4/4 | S: C5/4"Hal-" D5/4 E5/2"lo"\n', tmp_path)
    (s,) = _lines(xml)
    assert s[0][3] == ("start",) and s[1][3] == ("stop",)
    assert rep.extenders_added == 0 and "<extend" not in xml


def test_text_from_a_line_singing_the_same_rhythm(tmp_path):
    text = """PARTS: S=Soprano; A=Alto
m1 time=4/4 | S: C5/4"Nach-" D5/4"ti-" E5/2"gall" | A: A4/4 B4/4 C5/2
m2 | S: F5/2"singt" G5/2"leis" | A: D5/2 E5/2
"""
    xml, rep = _sing(text, tmp_path)
    alto = [n[1] for n in _lines(xml)[1]]
    assert alto == ["Nach", "ti", "gall", "singt", "leis"]
    assert _syllabic(xml, 1) == [("begin", "Nach"), ("middle", "ti"), ("end", "gall"), ("single", "singt"), ("single", "leis")]
    assert rep.filled_parallel == 5 and rep.unresolved == 0


def test_accompaniment_keeps_its_vocable_not_the_melody(tmp_path):
    # the altos sing "doo" on the offbeats; the melody's text must not land on their notes
    text = """PARTS: S=Soprano; A=Alto
m1 time=4/4 | S: C5/4"Son-" C5/4"ne" D5/4"geht" E5/4"auf" | A: r/4 A4/4"doo" r/4 A4/4
m2 | S: F5/4"und" E5/4"der" D5/4"Tag" C5/4"kommt" | A: r/4 G4/4 r/4 G4/4
"""
    xml, rep = _sing(text, tmp_path)
    alto = [n[1] for n in _lines(xml)[1] if n[0] != "r"]
    assert alto == ["doo"] * 4
    assert 'color="#808080"' in xml  # guessed, for review
    assert rep.filled_parallel == 0 and rep.filled_vocable + rep.filled_repeat == 3


def test_ostinato_measure_takes_the_text_printed_once(tmp_path):
    text = """PARTS: B=Bass
m1 time=4/4 | B: C3/4"ba" C3/8"da" C3/8"da" r/4 G2/4"bap"
m2 | B: D3/4 D3/8 D3/8 r/4 A2/4
"""
    xml, rep = _sing(text, tmp_path)
    b = [n[1] for n in _lines(xml)[0] if n[0] != "r"]
    assert b == ["ba", "da", "da", "bap"] * 2
    assert rep.filled_repeat == 4


def test_no_text_anywhere_is_counted_not_invented(tmp_path):
    xml, rep = _sing("PARTS: S=Soprano\nm1 time=4/4 | S: C5/4 D5/4 r/4 E5/4\n", tmp_path)
    assert rep.unresolved == 3 and "<lyric" not in xml


def test_copied_word_end_without_a_word_start_becomes_a_word(tmp_path):
    # the source line misreads "Look" as the end of a word after "ward" (a word end)
    text = """PARTS: T=Tenor; B=Bass
m1 time=3/4 | T: C4/4"up-" D4/4"ward" E4/4"Look" | B: C3/4 D3/4 E3/4
"""
    xml = re.sub(r"<syllabic>single</syllabic>(\s*)<text>Look", r"<syllabic>end</syllabic>\1<text>Look",
                 _xml(text, tmp_path))
    assert "<syllabic>end</syllabic>" in xml
    out, _ = sung.sing(xml)
    assert _syllabic(out, 1) == [("begin", "up"), ("end", "ward"), ("single", "Look")]


def test_singing_twice_changes_nothing_and_moves_no_note(tmp_path):
    text = """PARTS: S=Soprano; A=Alto
m1 time=4/4 | S: C5/4"la" D5/4 E5/2"lo" | A: A4/4 B4/4 C5/2
"""
    xml0 = _xml(text, tmp_path)
    once, _ = sung.sing(xml0)
    twice, rep2 = sung.sing(once)
    assert (rep2.filled_parallel, rep2.filled_vocable, rep2.filled_repeat, rep2.slurs_added, rep2.extenders_added) == (0,) * 5
    notes = lambda x: [(n.findtext("pitch/step"), n.findtext("duration")) for n in ET.fromstring(x).iter("note")]
    assert notes(xml0) == notes(once) == notes(twice)
    for n in ET.fromstring(twice).iter("note"):
        assert len([ly for ly in n.findall("lyric") if ly.get("number", "1") == "1"]) <= 1


def test_ground_truth_melismas_come_back(tmp_path):
    """Slurs and extender lines removed from a ground truth are put back by the rules."""
    gt = manifest.ROOT / "benchmark" / "gt" / "walking-in-the-air.musicxml"
    if not gt.exists():
        pytest.skip("ground truth not available (set SCANEVAL_DATA)")
    import sys
    sys.path.insert(0, str(manifest.CODE_ROOT / "tools"))
    from sung_check import check_melismas
    m = check_melismas(gt.read_text())
    assert m["ext_match"] / m["ext_gt"] >= 0.95
    assert m["slur_match"] / m["slur_gt"] >= 0.65


def test_held_syllable_is_not_filled_with_the_other_voices_words(tmp_path):
    # the second voice holds "love" while the first sings on; then it sings the words itself
    text = """PARTS: T=Tenor 1; U=Tenor 2
m1 time=4/4 | T: C4/4"Love" D4/4"of" E4/4"my" F4/4"life" | U: C4/2"love" D4/2
m2 | T: G4/1 | U: E4/4"of" F4/4"my" G4/2"life"
"""
    xml, rep = _sing(text, tmp_path)
    second = _lines(xml)[1]
    assert second[0][1:3] == ("love", "start") and second[1][1:3] == (None, "stop")
    assert rep.filled_parallel == 0
