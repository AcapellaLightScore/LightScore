"""scaneval.escalate with a stub model: no network, no data folder."""
import json
from types import SimpleNamespace

from scaneval import escalate

FINAL = """PARTS: S=Soprano; A=Alto
m1 key=0 time=4/4 | S: C5/4 D5/4 E5/2 | A: A4/2 G4/2
m2 | S: F5/1 | A: R
m3 | S: G5/2 G5/2 | A: C4/1 & E4/2 E4/4 E4/4
"""

ANSWER = """```scoretext
m1 key=0 time=4/4 | S: C5/4 D5/4 F5/2 | A: B4/2 G4/2
m2 | S: F5/2 | A: R
m3 | S: G5/2 A5/2 | A: C4/1 & E4/2 E4/2 E4/4
```"""


def _job(tmp_path, spots, status=None):
    w = tmp_path / "piece__photo__harness"
    w.mkdir()
    (w / "scoretext.txt").write_text(FINAL)
    (w / "p1s1.jpg").write_bytes(b"jpeg")
    units = [{"unit": "p1s1", "first": 1, "last": 3, "warped": True, "text": "\n".join(FINAL.splitlines()[1:])}]
    (w / "log.json").write_text(json.dumps({
        "overview": {"parts": [{"id": "S", "name": "Soprano", "clef": "treble"}, {"id": "A", "name": "Alto", "clef": "treble"}]},
        "located": [[{}]], "uncertain_spots": spots, "cell_status": status or {}, "units": units}))
    return escalate.load_job(w)


def test_marked_cells_from_spots_and_homr(tmp_path):
    job = _job(tmp_path, [{"first": 1, "last": 2, "part": 0}, {"first": 3, "last": 3, "part": None}],
               {"p1s1|0|1": "homr", "p1s1|1|1": "confirmed"})
    assert escalate.marked_cells(job) == {(1, "S"), (2, "S"), (3, "S"), (3, "A")}
    assert (1, "A") in escalate.marked_cells(job, with_homr=True)
    assert (2, "A") not in escalate.marked_cells(job, with_homr=True)


def test_only_marked_cells_change_and_short_cells_are_rejected():
    cells = [(1, "S"), (2, "S"), (3, "A")]
    text, changed, rejected = escalate.apply(FINAL, ANSWER, cells, ["S", "A"])
    lines = text.splitlines()
    assert lines[1] == "m1 key=0 time=4/4 | S: C5/4 D5/4 F5/2 | A: A4/2 G4/2"  # A m1 not marked: kept
    assert lines[2] == "m2 | S: F5/1 | A: R"  # half a measure: rejected
    assert lines[3] == "m3 | S: G5/2 G5/2 | A: C4/1 & E4/2 E4/4 E4/4"  # second voice too long: rejected
    assert [(c["measure"], c["part"]) for c in changed] == [(1, "S")]
    assert {(r["measure"], r["part"]) for r in rejected} == {(2, "S"), (3, "A")}


def test_a_bar_rest_and_a_divided_cell_that_fits_are_taken():
    answer = "m2 | S: R | A: R\nm3 | S: G5/2 G5/2 | A: C4/1 & E4/2 E4/2"
    text, changed, rejected = escalate.apply(FINAL, answer, [(2, "S"), (3, "A")], ["S", "A"])
    assert "m2 | S: R | A: R" in text and "A: C4/1 & E4/2 E4/2" in text
    assert len(changed) == 2 and not rejected


def test_a_measure_missing_from_the_answer_keeps_the_old_cell():
    text, changed, rejected = escalate.apply(FINAL, "m1 | S: C5/1 | A: R", [(3, "S")], ["S", "A"])
    assert text == FINAL and not changed and rejected[0]["why"] == "not in the answer"


def test_prompt_lists_the_cells_and_the_clefs(tmp_path):
    job = _job(tmp_path, [{"first": 1, "last": 2, "part": 0}, {"first": 3, "last": 3, "part": 1}])
    s = escalate.systems(job, escalate.marked_cells(job))[0]
    p = escalate.build_prompt(job, s)
    assert "- S: m1-m2" in p and "- A: m3" in p and "treble clef" in p and "straightened" in p
    assert "m3 | S: G5/2 G5/2" in p


def test_escalate_job_calls_once_per_system_and_reuses_the_stored_answer(tmp_path):
    job = _job(tmp_path, [{"first": 1, "last": 3, "part": 0}])
    calls = []

    def stub(provider, model, system, images, prompt, effort="high"):
        calls.append((model, images[0][0]))
        return SimpleNamespace(text=ANSWER, cost_usd=0.01, input_tokens=1, output_tokens=1)

    out = tmp_path / "out"
    r = escalate.escalate_job(job, out, "stub", "strong", call=stub)
    assert calls == [("strong", "image/jpeg")]
    assert r["systems"] == 1 and r["cells"] == 3 and r["cells_changed"] == 2 and r["cells_rejected"] == 1
    assert r["cost_paid_usd"] == 0.01
    assert "F5/2 | A: A4/2" in (out / "escalated.scoretext.txt").read_text()
    assert (out / "escalated.musicxml").exists()
    r2 = escalate.escalate_job(job, out, "stub", "strong", call=stub)
    assert len(calls) == 1 and r2["cost_paid_usd"] == 0 and r2["cost_usd"] == 0.01


def test_a_failed_call_keeps_the_reading(tmp_path):
    job = _job(tmp_path, [{"first": 1, "last": 1, "part": 0}])

    def boom(*a, **k):
        raise RuntimeError("no network in tests")

    r = escalate.escalate_job(job, tmp_path / "out", "stub", "strong", call=boom)
    assert r["failed"] and r["cells_changed"] == 0
    assert (tmp_path / "out" / "escalated.scoretext.txt").read_text() == FINAL


def test_dry_run_calls_nothing(tmp_path):
    job = _job(tmp_path, [{"first": 1, "last": 3, "part": None}])

    def never(*a, **k):
        raise AssertionError("dry run must not call")

    r = escalate.escalate_job(job, tmp_path / "out", "stub", "strong", call=never, dry_run=True)
    assert r["systems"] == 1 and r["cells"] == 6 and r["prompt_chars"] > 0


def test_the_measure_comes_from_the_other_parts_not_from_an_overlong_old_cell():
    final = "PARTS: S=Soprano; A=Alto; T=Tenor\nm1 key=0 time=4/4 | S: C5/1 | A: A4/1 | T: E4/1 E4/4\n"
    text, changed, rejected = escalate.apply(final, "m1 | S: C5/1 | A: A4/1 | T: E4/1", [(1, "T")], ["S", "A", "T"])
    assert "T: E4/1" in text and text.count("E4/4") == 0 and len(changed) == 1 and not rejected


def test_syllables_the_model_drops_are_kept_note_by_note():
    assert escalate.keep_lyrics('C4/4"Pars-" D4/4"ley" r/4 E4/4~"sage" E4/4', "C4/4 B3/4 r/4 E4/4~ E4/4") == \
        'C4/4"Pars-" B3/4"ley" r/4 E4/4~"sage" E4/4'
    assert escalate.keep_lyrics('C4/4"a" D4/4"b"', "C4/2") == "C4/2"  # other note count: left alone
    assert escalate.keep_lyrics('C4/4"a" D4/4"b"', 'C4/4"x" D4/4') == 'C4/4"x" D4/4'  # has syllables: its own


def test_a_divided_voice_without_syllables_gets_them_from_the_other_voice():
    assert escalate.keep_lyrics('B3/4"ma-" C4/4"ry" A3/4"and"', 'B3/4"ma-" C4/4"ry" A3/4"and" & G3/4 A3/4 A3/4') == \
        'B3/4"ma-" C4/4"ry" A3/4"and" & G3/4"ma-" A3/4"ry" A3/4"and"'
    assert escalate.keep_lyrics('A3/4"leave" A3/4"your"', 'A3/4 A3/4 & A3/4"leave" A3/4"your"') == \
        'A3/4"leave" A3/4"your" & A3/4"leave" A3/4"your"'


def test_notes_both_readings_agreed_on_keep_their_pitch():
    old, new = "G2/8 r/16 G2/16 E2/8 r/16 E2/16", "F2/8 r/16 G2/16 F2/8 r/16 E2/16"
    assert escalate.lock_agreed(old, new, {0}) == ("G2/8 r/16 G2/16 F2/8 r/16 E2/16", 1)
    assert escalate.lock_agreed(old, "F2/4 G2/16 E2/8 r/16 E2/16", {0}) == ("F2/4 G2/16 E2/8 r/16 E2/16", 0)  # other rhythm
