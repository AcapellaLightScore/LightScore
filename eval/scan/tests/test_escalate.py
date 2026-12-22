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
        "located": [[{}]], "uncertain_spots": [{"why": "no second reading", **sp} for sp in spots], "cell_status": status or {}, "units": units}))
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


def test_prompt_names_a_clef_change_only_where_the_image_has_it(tmp_path):
    job = _job(tmp_path, [{"first": 1, "last": 2, "part": 0}])
    s = escalate.systems(job, escalate.marked_cells(job))[0]
    plain = escalate.build_prompt(job, s)
    job.final = job.final.replace("\n", "\nCLEFS: S=treble8; S@2=treble; S@9=treble8\n", 1)
    p = escalate.build_prompt(job, s)
    assert "S has another clef in m2-m3: treble clef, pitches as written" in p
    job.final = job.final.replace("S@2=treble; S@9", "S@8=treble; S@9")
    assert escalate.build_prompt(job, s) == plain  # the key of stored answers stays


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


# ---- harness step (+escalate, harness-v35), stub model only


def _stub(answer=ANSWER, calls=None):
    def call(provider, model, system, images, prompt, effort="high"):
        if calls is not None:
            calls.append((provider, model, effort))
        return SimpleNamespace(text=answer, cost_usd=0.02, input_tokens=1, output_tokens=1, meta={})
    return call


def test_run_step_escalates_in_the_work_folder_and_stores_answers(tmp_path):
    job = _job(tmp_path, [{"first": 1, "last": 3, "part": 0}])
    calls = []
    text, rep, _ = escalate.run_step(job.workdir, "stub", "strong", "high", _stub(calls=calls))
    assert calls == [("stub", "strong", "high")]
    assert "S: C5/4 D5/4 F5/2 | A: A4/2" in text and rep["cells"] == 3 and rep["cells_changed"] == 2
    assert rep["cost_paid_usd"] == 0.02 and (job.workdir / "escalate" / "changes.json").exists()
    text2, rep2, _ = escalate.run_step(job.workdir, "stub", "strong", "high", _stub(calls=calls))
    assert text2 == text and len(calls) == 1 and rep2["cost_paid_usd"] == 0  # same folder: stored answer


def test_run_step_with_nothing_marked_calls_nothing(tmp_path):
    job = _job(tmp_path, [])

    def never(*a, **k):
        raise AssertionError("nothing marked: no call")

    text, rep, _ = escalate.run_step(job.workdir, "stub", "strong", "high", never)
    assert text == FINAL and rep["systems"] == 0 and rep["cost_usd"] == 0
    assert not (job.workdir / "escalate").exists()


def test_run_step_loads_a_folder_named_by_the_app(tmp_path):
    job = _job(tmp_path, [{"first": 1, "last": 1, "part": 0}])
    app_dir = job.workdir.rename(tmp_path / "job-1")
    text, rep, _ = escalate.run_step(app_dir, "stub", "strong", "high", _stub())
    assert rep["cells_changed"] == 1 and "F5/2 | A: A4/2" in text


def test_harness_option_escalate():
    from scaneval.runners.harness import HarnessRunner, escalate_setting

    assert escalate_setting(None, "openai") is None
    assert escalate_setting("1", "openai") == ("openai", "gpt-6.2-sol", "high")
    assert escalate_setting("1", "openrouter") == ("openrouter", "openai/gpt-6.2-sol", "high")
    assert escalate_setting("openai:gpt-6.2-astra:medium", "openai") == ("openai", "gpt-6.2-astra", "medium")
    assert escalate_setting("openrouter:openai/gpt-6.2-sol:free", "openai") == ("openrouter", "openai/gpt-6.2-sol:free", "high")
    r = HarnessRunner.from_method("harness:openai:gpt-6.1-terra:none+aux=low+escalate")
    assert r.escalate == ("openai", "gpt-6.2-sol", "high") and r.config()["escalate"].startswith("escalate-v3:")
    assert "escalate" not in HarnessRunner.from_method("harness:openai:gpt-6.1-terra:none+aux=low").config()


def _runner(monkeypatch, answer=ANSWER, fail=None):
    from scaneval import llm
    from scaneval.runners.harness import HarnessRunner

    r = HarnessRunner.from_method("harness:openai:gpt-6.1-terra:none+escalate")
    r._ledger, r._cancel, r._deadline = [], None, None

    def complete(provider, model, system, images, prompt, **kw):
        if fail:
            raise fail
        return SimpleNamespace(text=answer, cost_usd=0.02, input_tokens=1, output_tokens=1, meta={})
    monkeypatch.setattr(llm, "complete", complete)
    return r


def test_harness_step_writes_the_escalated_reading_and_logs_it(tmp_path, monkeypatch):
    job = _job(tmp_path, [{"first": 1, "last": 3, "part": 0}])
    r = _runner(monkeypatch)
    notes = []
    text, rep = r._escalate(job.workdir, FINAL, notes, job.log["uncertain_spots"])[:2]
    assert "F5/2 | A: A4/2" in text and (job.workdir / "scoretext.txt").read_text() == text
    assert (job.workdir / "scoretext.before_escalation.txt").read_text() == FINAL
    assert json.loads((job.workdir / "log.json").read_text())["escalation"]["cells_changed"] == 2
    assert [c.meta["stage"] for c in r._ledger] == ["escalate"] and "2 of 3" in notes[0]


def test_harness_step_keeps_the_reading_when_the_model_fails(tmp_path, monkeypatch):
    job = _job(tmp_path, [{"first": 1, "last": 3, "part": 0}])
    r = _runner(monkeypatch, fail=RuntimeError("no network in tests"))
    text, rep = r._escalate(job.workdir, FINAL, [], job.log["uncertain_spots"])[:2]
    assert text == FINAL and rep["failed"] and not (job.workdir / "scoretext.before_escalation.txt").exists()


def test_harness_step_stops_on_cancel_and_keeps_the_reading_at_the_deadline(tmp_path, monkeypatch):
    import threading
    import time

    import pytest

    from scaneval import llm

    job = _job(tmp_path, [{"first": 1, "last": 3, "part": 0}])
    r = _runner(monkeypatch)
    r._deadline = time.perf_counter() - 1
    text, rep = r._escalate(job.workdir, FINAL, [], job.log["uncertain_spots"])[:2]
    assert text == FINAL and rep["failed"] and not r._ledger
    r._deadline, r._cancel = None, threading.Event()
    r._cancel.set()
    with pytest.raises(llm.Stopped):
        r._escalate(job.workdir, FINAL, [], job.log["uncertain_spots"])


def test_marks_after_escalation_drop_cells_read_the_same_way(tmp_path):
    # S m1-m3 marked: m1 changed (taken), m2 rejected (half a measure), m3 read the same way
    job = _job(tmp_path, [{"first": 1, "last": 3, "part": 0, "why": "no second reading", "code": "unread"},
                          {"first": 2, "last": 2, "part": 1, "why": "other rhythm", "code": "rhythm"}])
    answer = ANSWER.replace("S: G5/2 A5/2", "S: G5/2 G5/2")
    text, rep, spots = escalate.run_step(job.workdir, "stub", "strong", "high", _stub(answer))
    by = {(s["part"], s["first"], s["last"]): s for s in spots}
    assert by[(0, 1, 1)]["code"] == "escalated" and by[(0, 1, 1)]["was"] == "unread"
    assert by[(0, 2, 2)]["code"] == "unread"  # rejected: the old mark stays
    assert (0, 3, 3) not in by  # read the same way: no longer marked
    assert (1, 2, 2) not in by  # A m2 "R" read the same way
    assert rep["marks_before"] == 4 and rep["marks_after"] == 2


def test_marks_of_systems_not_asked_stay(tmp_path):
    spots = [{"first": 1, "last": 3, "part": None, "why": "image not normal", "code": "not_normal"}]
    assert escalate.remark(spots, [], ["S", "A"]) == spots


def test_the_cap_asks_the_most_marked_systems_first_and_stops_at_the_cap(tmp_path):
    job = _job(tmp_path, [{"first": 1, "last": 3, "part": None}])
    sys_ = escalate.systems(job, escalate.marked_cells(job))
    est = escalate.estimate_usd("gpt-6.2-sol", escalate.build_prompt(job, sys_[0]))
    assert 0.01 < est < 0.06
    assert escalate.within_cap(job, sys_, "gpt-6.2-sol", est * 0.9) == []
    assert len(escalate.within_cap(job, sys_, "gpt-6.2-sol", est * 1.1)) == 1
    assert escalate.estimate_usd("openai/gpt-6.2-sol", "x" * 2000) == escalate.estimate_usd("gpt-6.2-sol", "x" * 2000)
    calls = []
    text, rep, spots = escalate.run_step(job.workdir, "stub", "strong", "high", _stub(calls=calls), cap_usd=0.001)
    assert not calls and text == FINAL and rep["systems"] == 0 and rep["systems_marked"] == 1
    assert spots == job.log["uncertain_spots"]  # nothing asked: marks as they were


def test_harness_cap_option():
    from scaneval.runners.harness import HarnessRunner

    assert HarnessRunner.from_method("harness:openai:gpt-6.1-terra:none+escalate").escalate_cap_usd == 0.15
    assert HarnessRunner.from_method("harness:openai:gpt-6.1-terra:none+escalate+esccap=0").escalate_cap_usd is None
    assert HarnessRunner.from_method("harness:openai:gpt-6.1-terra:none+escalate+esccap=30").escalate_cap_usd == 0.30


def test_harness_step_writes_the_new_marks_into_the_log(tmp_path, monkeypatch):
    job = _job(tmp_path, [{"first": 1, "last": 3, "part": 0, "why": "no second reading", "code": "unread"}])
    r = _runner(monkeypatch, answer=ANSWER.replace("S: G5/2 A5/2", "S: G5/2 G5/2"))
    text, rep, spots = r._escalate(job.workdir, FINAL, [], job.log["uncertain_spots"])
    log = json.loads((job.workdir / "log.json").read_text())
    assert log["uncertain_spots"] == spots and log["uncertain_spots_before_escalation"] == job.log["uncertain_spots"]
    assert any(u.startswith("m1 S: uncertain (re-read by a second model") for u in log["uncertain"])
    assert "m2 S: uncertain (no second reading)" in log["uncertain"] and len(log["uncertain"]) == 2
