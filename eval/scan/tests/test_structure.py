"""ScoreText v2: repeat signs, endings, jump marks and verses (scaneval.structure)."""

import re

import pytest

from scaneval import events, manifest, scoretext, structure
from scaneval.structure import Bar

TEXT = '''PARTS: S=Soprano; B=Bass
m1 key=-3 time=4/4 segno | S: C5/4"Sing""Hum" D5/4"with""a" E5/4"us.""tune." r/4 | B: C3/1
m2 repeat-start | S: C5/4"Sun-" D5/4"ny" E5/2"mor-" | B: C3/1
m3 ending=1 | S: C5/2"ning" r/2 | B: C3/1
m4 ending=1 repeat-end to-coda | S: C5/1 | B: C3/1
m5 ending=2,3 | S: C5/4"""la-" D5/4"""la" E5/2 | B: C3/1
m6 repeat-end=3 ds-al-coda | S: C5/1 | B: C3/1
m7 coda | S: C5/1"end" | B: C3/1
m8 fine dc-al-fine | S: C5/1 | B: C3/1
'''

EXPECTED = [
    Bar(marks=("segno",)),
    Bar(repeat_start=True),
    Bar(ending=(1,)),
    Bar(repeat_end=2, ending=(1,), marks=("to-coda",)),
    Bar(ending=(2, 3)),
    Bar(repeat_end=3, marks=("ds-al-coda",)),
    Bar(marks=("coda",)),
    Bar(marks=("fine", "dc-al-fine")),
]


def _roundtrip(tmp_path, text=TEXT):
    out = tmp_path / "s.musicxml"
    rep = scoretext.to_musicxml(text, out)
    return out, rep, events.parse(out)


def test_head_words_become_musicxml_and_come_back(tmp_path):
    out, rep, s = _roundtrip(tmp_path)
    assert rep.bad_tokens == []
    assert structure.bars(s) == EXPECTED
    xml = out.read_text()
    assert xml.count('<repeat direction="forward"') == 2  # in both parts
    assert '<repeat direction="backward" times="3"' in xml
    assert re.search(r'<ending number="1" type="start"', xml)
    assert re.search(r'<ending number="2, ?3" type="start"', xml)
    assert "<segno" in xml and "<coda" in xml


def test_text_round_trip_is_exact(tmp_path):
    _, _, s = _roundtrip(tmp_path)
    again = scoretext.from_score(s, structure=True)
    heads = [ln.split("|")[0].split(None, 1)[1:] for ln in again.splitlines() if ln.startswith("m")]
    want = [ln.split("|")[0].split(None, 1)[1:] for ln in TEXT.splitlines() if ln.startswith("m")]
    assert heads == want


def test_verses_with_hyphens_and_gaps(tmp_path):
    _, _, s = _roundtrip(tmp_path)
    v = structure.verses(s)
    sop = sorted((k, row) for k, row in v.items() if k[0] == 0)
    rows = [row for _, row in sop]
    assert rows[0] == (("Sing", "single"), ("Hum", "single"))
    assert rows[2] == (("us.", "single"), ("tune.", "single"))
    # m5: nothing in verse 1, a two-syllable word in verse 2
    m5 = [row for k, row in sop if k[1] == 4]
    assert m5 == [(("", ""), ("la", "begin")), (("", ""), ("la", "end"))]
    # verse 1 goes on undisturbed by verse 2: "Sun-" "ny" "mor-" "ning"
    m2 = [row[0] for k, row in sop if k[1] in (1, 2)]
    assert [x[1] for x in m2] == ["begin", "end", "begin", "end"]


def test_v1_text_is_unchanged_and_v1_writer_leaves_structure_out(tmp_path):
    _, _, s = _roundtrip(tmp_path)
    plain = scoretext.from_score(s)
    assert "repeat-start" not in plain and "ending=" not in plain and '""' not in plain
    assert 'C5/4"Sing"' in plain and '"Hum"' not in plain


def test_unknown_head_word_is_reported_and_skipped(tmp_path):
    text = "PARTS: S=Soprano\nm1 time=4/4 repeat-begin | S: C5/1\n"
    _, rep, s = _roundtrip(tmp_path, text)
    assert rep.unknown_head == ["m1: head word repeat-begin"] and rep.bad_tokens == []
    assert structure.bars(s) == [Bar()]


def test_jump_words_in_plain_text_directions():
    import music21 as m21

    for words, mark in [("D.S. al Coda", "ds-al-coda"), ("D.C. al Fine", "dc-al-fine"), ("To Coda", "to-coda"),
                        ("D.C.", "dc"), ("Fine", "fine"), ("dolce", None)]:
        assert structure.mark_of(m21.expressions.TextExpression(words)) == mark


@pytest.mark.parametrize("pid", [p["id"] for p in manifest.load()["pieces"]])
def test_ground_truth_structure_round_trip(pid, tmp_path):
    gt = manifest.ROOT / manifest.piece(pid)["ground_truth"]["normalized"]
    if not gt.exists():
        pytest.skip("no data ($SCANEVAL_DATA)")
    s = events.parse(gt)
    from scaneval import percussion
    percussion.split(s)  # ScoreText holds pitches only
    _, rep, s2 = _roundtrip(tmp_path, scoretext.from_score(s, structure=True))
    assert structure.bars(s2) == structure.bars(s)
    v1, v2 = structure.verses(s), structure.verses(s2)
    assert {k: tuple(t for t, _ in r) for k, r in v2.items()} == {k: tuple(t for t, _ in r) for k, r in v1.items()}
