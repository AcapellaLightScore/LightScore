"""Order of performance, unfolding as sung (scaneval.unfold) and the structure metrics."""

import xml.etree.ElementTree as ET

import pytest

from scaneval import evaluate, events, manifest, scoretext, structure, sung, unfold
from scaneval.structure import Bar

B = Bar


def order(bars):
    return [i + 1 for i in structure.play_order(bars)]  # as measure numbers 1..n


def test_simple_repeat_and_endings():
    assert order([B(), B(repeat_start=True), B(), B(repeat_end=2), B()]) == [1, 2, 3, 4, 2, 3, 4, 5]
    bars = [B(), B(repeat_start=True), B(), B(ending=(1,), repeat_end=2), B(ending=(2,)), B()]
    assert order(bars) == [1, 2, 3, 4, 2, 3, 5, 6]


def test_three_passes_with_shared_ending():
    bars = [B(repeat_start=True), B(ending=(1, 2), repeat_end=3), B(ending=(3,)), B()]
    assert order(bars) == [1, 2, 1, 2, 1, 3, 4]


def test_end_without_start_goes_back_to_the_beginning_or_the_last_repeat():
    assert order([B(), B(repeat_end=2), B(), B(repeat_end=2)]) == [1, 2, 1, 2, 3, 4, 3, 4]


def test_start_sign_alone_repeats_nothing():
    assert order([B(), B(repeat_start=True), B(), B()]) == [1, 2, 3, 4]


def test_dc_al_fine_takes_no_repeat_again():
    bars = [B(repeat_start=True), B(repeat_end=2, marks=("fine",)), B(), B(marks=("dc-al-fine",))]
    assert order(bars) == [1, 2, 1, 2, 3, 4, 1, 2]


def test_ds_al_coda_with_endings():
    bars = [B(), B(marks=("segno",)), B(ending=(1,), repeat_end=2), B(ending=(2,), marks=("to-coda",)),
            B(marks=("ds-al-coda",)), B(marks=("coda",)), B()]
    # 1 2 3 | back to 1 (no start sign) 2, ending 2: 4 5 | D.S.: 2, last ending 4 -> coda 6 7
    assert order(bars) == [1, 2, 3, 1, 2, 4, 5, 2, 4, 6, 7]


TEXT = '''PARTS: S=Soprano; A=Alto
m1 key=0 time=4/4 | S: C5/1"Hm" | A: A4/1"Hm"
m2 time=3/4 repeat-start | S: C5/4"Sing""Hum" D5/4"a""the" E5/4"song""tune" | A: A4/2.
m3 ending=1 repeat-end | S: C5/2"now" r/4 | A: A4/2"now" r/4
m4 time=4/4 ending=2 | S: C5/1"end" | A: A4/1"end"
'''


def _sung_tree(tmp_path, text=TEXT, unfold_=True):
    f = tmp_path / "s.musicxml"
    scoretext.to_musicxml(text, f)
    out, rep = sung.sing(f.read_text(), unfold=unfold_)
    return ET.fromstring(out), rep


def _texts(root, part=0):
    p = root.findall("part")[part]
    return [[n.findtext("lyric/text") for n in m.findall("note") if n.find("rest") is None] for m in p.findall("measure")]


def test_unfold_order_verses_and_no_structure_left(tmp_path):
    root, rep = _sung_tree(tmp_path)
    assert rep.unfolded["printed"] == 4 and rep.unfolded["sung"] == 5
    assert rep.unfolded["order"] == ["1", "2", "3", "2", "4"]
    assert _texts(root) == [["Hm"], ["Sing", "a", "song"], ["now"], ["Hum", "the", "tune"], ["end"]]
    assert {ly.get("number") for ly in root.iter("lyric")} == {"1"}
    assert not [e for e in root.iter() if e.tag in ("repeat", "ending")]
    assert [m.get("number") for m in root.find("part").findall("measure")] == ["1", "2", "3", "4", "5"]


def test_alto_without_verse_two_keeps_its_text_on_both_passes(tmp_path):
    root, _ = _sung_tree(tmp_path)
    alto = _texts(root, 1)
    # m2 has no text in the alto: held from "Hm" in both passes (melisma), never another verse
    assert alto[2] == ["now"] and alto[4] == ["end"]


def test_time_signature_restored_after_the_jump(tmp_path):
    # m3 is 3/4 like m2; make m3 4/4 so the jump back from it to m2 needs 3/4 again
    text = TEXT.replace("m3 ending=1 repeat-end | S: C5/2\"now\" r/4 | A: A4/2\"now\" r/4",
                        "m3 time=4/4 ending=1 repeat-end | S: C5/1\"now\" | A: A4/1\"now\"")
    root, _ = _sung_tree(tmp_path, text)
    m4 = root.find("part").findall("measure")[3]  # second pass of m2
    assert m4.find("attributes/time/beats").text == "3"


def test_lower_voice_text_on_a_second_line_is_kept(tmp_path):
    xml = (tmp_path / "x.musicxml")
    scoretext.to_musicxml('PARTS: S=Soprano\nm1 time=4/4 | S: C5/2"la" D5/2"la" & A4/2"""oh" B4/2"""ah"\n', xml)
    root = ET.fromstring(xml.read_text())
    unfold.unfold(root)
    lower = [n for n in root.iter("note") if n.findtext("voice") == "2"]
    assert [(n.find("lyric").get("number"), n.findtext("lyric/text")) for n in lower] == [("1", "oh"), ("1", "ah")]


def test_printed_order_kept_on_request(tmp_path):
    root, rep = _sung_tree(tmp_path, unfold_=False)
    assert rep.unfolded == {} and len(root.find("part").findall("measure")) == 4


def test_structure_metrics_on_made_up_scores(tmp_path):
    gt, pred = tmp_path / "gt.musicxml", tmp_path / "pred.musicxml"
    scoretext.to_musicxml(TEXT, gt)
    scoretext.to_musicxml(TEXT.replace("ending=2", "ending=3").replace('"song""tune"', '"song""moon"'), pred)
    r = evaluate.evaluate_files(gt, pred).summary()
    assert r["note_accuracy"] == 1.0
    # verse 2: three syllables, one wrong
    assert r["verse_accuracy"] == pytest.approx(2 / 3)
    # items: repeat start m2, repeat end m3, ending 1 at m3, ending 2 at m4 -> ending 2 missing, 3 extra
    assert r["structure_counts"]["gt_structure_items"] == 4
    assert r["structure_accuracy"] == pytest.approx(1 - 2 / 4)
    plain = tmp_path / "plain.musicxml"
    scoretext.to_musicxml(scoretext.from_score(events.parse(gt)), plain)
    r2 = evaluate.evaluate_files(gt, plain).summary()
    assert r2["verse_accuracy"] == 0.0 and r2["structure_accuracy"] == 0.0 and r2["order_accuracy"] < 1


PIECES = [p["id"] for p in manifest.load()["pieces"]]


@pytest.mark.parametrize("pid", PIECES)
def test_ground_truth_bars_same_from_xml_and_music21(pid):
    gt = manifest.ROOT / manifest.piece(pid)["ground_truth"]["normalized"]
    if not gt.exists():
        pytest.skip("no data ($SCANEVAL_DATA)")
    assert structure.bars_xml(ET.parse(gt).getroot()) == structure.bars(events.parse(gt))


@pytest.mark.parametrize("pid,printed,sung_", [("misty", 44, 51), ("love-of-my-life", 60, 71),
                                              ("everybody-wants-to-be-a-cat", 40, 40)])
def test_ground_truth_unfolds(pid, printed, sung_):
    gt = manifest.ROOT / manifest.piece(pid)["ground_truth"]["normalized"]
    if not gt.exists():
        pytest.skip("no data ($SCANEVAL_DATA)")
    out, rep = sung.sing(gt.read_text())
    assert (rep.unfolded["printed"], rep.unfolded["sung"]) == (printed, sung_)
    root = ET.fromstring(out)
    assert {ly.get("number") for ly in root.iter("lyric")} <= {"1"}
    assert evaluate.evaluate_files(gt, gt).summary()["order_accuracy"] in (None, 1.0)
