"""api.escalate(): the second, paid look at a finished job, and the suggestion for it. Stub model, no data folder."""
import json
import threading

import pytest

from scaneval import api, escalate, llm
from scaneval.runners import harness as H

FINAL = """PARTS: S=Soprano; A=Alto
m1 key=0 time=4/4 | S: C5/4 D5/4 E5/2 | A: A4/2 G4/2
m2 | S: F5/1 | A: R
m3 | S: G5/2 G5/2 | A: C4/1
m4 | S: C5/1 | A: E4/1
"""
ANSWERS = {"p1s1": "m1 key=0 time=4/4 | S: C5/4 D5/4 F5/2 | A: B4/2 G4/2\nm2 | S: F5/1 | A: R",
           "p1s2": "m3 | S: G5/2 A5/2 | A: C4/1\nm4 | S: C5/1 | A: E4/1"}
S_CELLS = [{"first": 1, "last": 3, "part": 0, "code": "unread", "why": "no second reading"}]


def _workdir(tmp_path, spots=S_CELLS, second="ok", **log):
    w = tmp_path / "job"
    w.mkdir()
    body = FINAL.splitlines()[1:]
    units = [{"unit": "p1s1", "first": 1, "last": 2, "text": "\n".join(body[:2])},
             {"unit": "p1s2", "first": 3, "last": 4, "text": "\n".join(body[2:])}]
    (w / "scoretext.txt").write_text(FINAL)
    for u in units:
        (w / f"{u['unit']}.jpg").write_bytes(b"jpeg " + u["unit"].encode())
    (w / "log.json").write_text(json.dumps({
        "overview": {"parts": [{"id": "S", "name": "Soprano", "clef": "treble"}, {"id": "A", "name": "Alto", "clef": "treble"}]},
        "located": [[{}]], "uncertain_spots": spots, "cell_status": {}, "units": units, "second_reading": second, **log}))
    H.rewrite_outputs(w, FINAL, w, [])
    first = api.Result(ok=True, workdir=w, musicxml=w / "prediction.musicxml", sung_musicxml=w / "prediction.sung.musicxml",
                       parts=["Soprano", "Alto"], second_reading=second, complete=True, cost_usd=0.2, notes=["first"],
                       escalation=escalate.suggestion(w, "photo", "gpt-6.2-sol", 0.15))
    api._finish(first, 0.0)
    return w


def _model(monkeypatch, calls, fail=()):
    def complete(provider, model, system, images, user, **k):
        unit = images[0][1].split()[1].decode()
        calls.append((provider, model, unit, k["effort"]))
        if unit in fail:
            raise fail[unit]
        return llm.LLMResult(text=ANSWERS[unit], model=model, input_tokens=1, output_tokens=1, cost_usd=0.02)
    monkeypatch.setattr(llm, "complete", complete)


def _files(w):
    return {f.name: f.read_bytes() for f in w.iterdir() if f.is_file()}


def test_the_suggestion_needs_a_photo_a_second_reading_and_enough_marks(tmp_path):
    w = _workdir(tmp_path)
    s = escalate.suggestion(w, "photo", "gpt-6.2-sol", 0.15)
    assert s["suggested"] and s["reason"] == "" and (s["cells_marked"], s["cells"], s["share"]) == (3, 8, 0.375)
    assert s["systems"] == s["systems_marked"] == 2 and 0 < s["estimate_usd"] <= 0.15
    p = escalate.suggestion(w, "pdf", "gpt-6.2-sol", 0.15)
    assert not p["suggested"] and p["reason"] == "pdf" and p["cells_marked"] == 3  # the numbers are there all the same
    none = escalate.suggestion(w, "photo", "gpt-6.2-sol", 0.001)
    assert not none["suggested"] and none["systems"] == 0  # the cap allows no system
    log = json.loads((w / "log.json").read_text())
    for change, reason in (({"second_reading": "failed: x"}, "no_second_reading"), ({"uncertain_spots": []}, "few_marks"),
                           ({"escalation": {"systems": 1}}, "done")):
        (w / "log.json").write_text(json.dumps({**log, **change}))
        assert escalate.suggestion(w, "photo", "gpt-6.2-sol", 0.15)["reason"] == reason


def test_the_share_decides_at_three_and_a_half_percent(tmp_path, monkeypatch):
    w = _workdir(tmp_path, spots=[{**S_CELLS[0], "last": 1}])  # 1 of 8 cells
    monkeypatch.setattr(escalate, "SUGGEST_SHARE", 0.125)
    assert escalate.suggestion(w, "photo", "gpt-6.2-sol", 0.15)["suggested"]
    monkeypatch.setattr(escalate, "SUGGEST_SHARE", 0.126)
    assert escalate.suggestion(w, "photo", "gpt-6.2-sol", 0.15)["reason"] == "few_marks"


def test_escalate_writes_its_own_files_and_leaves_the_first_result(tmp_path, monkeypatch):
    w, calls, ticks = _workdir(tmp_path), [], []
    before = _files(w)
    _model(monkeypatch, calls)
    res = api.escalate(w, progress=lambda *a: ticks.append(a))
    assert res.ok and res.error is None and res.complete and res.cost_usd == 0.04
    assert sorted(c[2] for c in calls) == ["p1s1", "p1s2"] and {c[:2] + c[3:] for c in calls} == {("openai", "gpt-6.2-sol", "high")}
    assert _files(w) == before
    assert res.musicxml == w / "escalated" / "prediction.musicxml" and res.sung_musicxml.parent == w / "escalated"
    assert "<step>B</step>" not in res.musicxml.read_text()  # the alto was not marked: its new reading is not taken
    assert [(c["measure"], c["part"], c["split_parts"], c["new"]) for c in res.escalation["changed"]] == \
        [(1, 0, [0], "C5/4 D5/4 F5/2"), (3, 0, [0], "G5/2 A5/2")]
    assert [(u["first"], u["last"], u["code"]) for u in res.uncertain] == [(1, 1, "escalated"), (3, 3, "escalated")]
    assert not res.escalation["suggested"] and res.escalation["reason"] == "done"
    assert ticks[0] == ("escalate", 0, 2) and ticks[-1] == ("escalate", 2, 2)
    assert json.loads((w / "escalated" / "result.json").read_text())["ok"] and json.loads(before["result.json"])["cost_usd"] == 0.2
    again = api.escalate(w)
    assert again.ok and again.cost_usd == 0 and len(calls) == 2 and again.escalation["changed"] == res.escalation["changed"]


def test_progress_counts_the_systems_of_this_call_not_those_of_the_first_estimate(tmp_path, monkeypatch):
    w, ticks = _workdir(tmp_path), []
    d = json.loads((w / "result.json").read_text())
    d["escalation"]["systems"] = 1  # the first result's cap allowed only one of the two
    (w / "result.json").write_text(json.dumps(d))
    _model(monkeypatch, [])
    assert api.escalate(w, cap_ct=None, progress=lambda *a: ticks.append(a)).ok
    assert ticks == [("escalate", 0, 2), ("escalate", 1, 2), ("escalate", 2, 2)]


def test_one_system_without_an_answer_keeps_its_reading(tmp_path, monkeypatch):
    w, calls = _workdir(tmp_path), []
    _model(monkeypatch, calls, fail={"p1s2": RuntimeError("503")})
    res = api.escalate(w)
    assert res.ok and res.cost_usd == 0.02 and [c["measure"] for c in res.escalation["changed"]] == [1]
    assert len(res.escalation["failed"]) == 1 and "1 of 2 systems" in res.notes[-1]
    assert [(u["first"], u["code"]) for u in res.uncertain if u["code"] == "unread"] == [(3, "unread")]
    _model(monkeypatch, calls)
    assert api.escalate(w).cost_usd == 0.02  # only the missing one is asked and paid


@pytest.mark.parametrize("error,kind", [(llm.FatalLLMError("no key"), "auth"), (RuntimeError("Error code: 402"), "auth"),
                                        (RuntimeError("503"), "failed")])
def test_no_answer_at_all_is_an_error_and_the_first_result_stays(tmp_path, monkeypatch, error, kind):
    w = _workdir(tmp_path)
    before = _files(w)
    _model(monkeypatch, [], fail={"p1s1": error, "p1s2": error})
    res = api.escalate(w)
    assert not res.ok and res.error_kind == kind and res.musicxml is None and res.cost_usd == 0
    assert _files(w) == before and not (w / "escalated" / "prediction.musicxml").exists()


def test_cancel_and_deadline(tmp_path, monkeypatch):
    w, calls, stop = _workdir(tmp_path), [], threading.Event()
    stop.set()
    _model(monkeypatch, calls)
    assert api.escalate(w, cancel=stop).error_kind == "cancelled"
    assert api.escalate(w, deadline_s=0).error_kind == "deadline" and not calls
    assert api.escalate(w).ok


def test_wrong_arguments_raise(tmp_path, monkeypatch):
    _model(monkeypatch, [])
    with pytest.raises(ValueError, match="no finished job"):
        api.escalate(tmp_path)
    w = _workdir(tmp_path, escalation={"systems": 1})
    with pytest.raises(ValueError, match="already"):
        api.escalate(w)
    with pytest.raises(ValueError, match="cap_ct"):
        api.escalate(w, cap_ct=0)
    api._finish(api.Result(ok=False, workdir=w, error_kind="no_score"), 0.0)
    with pytest.raises(ValueError, match="no result"):
        api.escalate(w)


def test_nothing_marked_costs_nothing(tmp_path, monkeypatch):
    calls = []
    _model(monkeypatch, calls)
    res = api.escalate(_workdir(tmp_path, spots=[]))
    assert res.ok and res.cost_usd == 0 and not calls and res.escalation["changed"] == []


def test_percussion_answers_of_an_earlier_run_in_the_folder_are_not_used(tmp_path):
    staves, units = [{"id": "D", "name": "Drums"}], [("p1s1", "m1 | S: C5/1"), ("p1s2", "m2 | S: C5/1")]
    for u, m in (("p1s1", 1), ("p1s2", 2)):
        (tmp_path / f"{u}.perc.txt").write_text(f"m{m} | D: x/4 x/4 x/4 x/4")
    track = lambda read: sorted(H._perc_tracks(tmp_path, staves, units, read)[0][2])
    assert track(None) == track(["p1s1", "p1s2"]) and set(track(["p1s1"])) < set(track(None))


def test_a_new_reading_in_the_folder_drops_the_old_closer_look(tmp_path, monkeypatch):
    w = _workdir(tmp_path)
    _model(monkeypatch, [])
    assert api.escalate(w).ok
    from scaneval.runners.base import RunOutput
    monkeypatch.setattr(H.HarnessRunner, "run", lambda self, *a, **k: RunOutput(None, error="overview returned no parts", extra={}))
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF")
    api.recognize(pdf=pdf, workdir=w, method="harness:openai:gpt-6.1-terra:none+aux=low")
    assert not any((w / "escalated").iterdir())
