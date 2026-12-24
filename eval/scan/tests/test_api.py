"""The integration surface: one call, uniform failures, page cache bound to the files, gate before the model."""
import json
import threading

import pytest
from PIL import Image

from scaneval import api, llm
from scaneval.runners import harness as H
from scaneval.runners.base import RunOutput

METHOD = "harness:openai:gpt-6.1-terra:none+aux=low"


def _res(text="upright", usd=0.01):
    return llm.LLMResult(text=text, model="fake", input_tokens=10, output_tokens=5, cost_usd=usd)


def _pdf(path, text):
    import pymupdf
    doc = pymupdf.open()
    doc.new_page(width=200, height=280).insert_text((20, 40), text)
    doc.save(path)
    return path


def _piece(tmp_path, **inputs):
    base = {"pdf": None, "scan": None, "photos": None}
    return {"id": "job", "cache_dir": str(tmp_path / "pages"), "inputs": {**base, **inputs}}


def _blank_photo(path, size=(1600, 1200)):
    Image.new("L", size, 255).save(path, quality=90)
    return str(path)


def test_page_cache_follows_the_files_not_the_name(tmp_path):
    r = H.HarnessRunner.from_method(METHOD)
    piece = _piece(tmp_path, pdf=str(_pdf(tmp_path / "a.pdf", "one")))
    p1, _, _ = r.prepare_pages(piece, "pdf")
    stamp = (tmp_path / "pages" / "source.json").read_text()
    first = (tmp_path / "pages" / "page-001.png").read_bytes()
    r.prepare_pages(piece, "pdf")  # same file: the cache is used
    assert (tmp_path / "pages" / "source.json").read_text() == stamp
    doc_two = _pdf(tmp_path / "b.pdf", "something else entirely, two lines\nlonger")
    (tmp_path / "a.pdf").write_bytes(doc_two.read_bytes())  # other content under the same name and id
    r.prepare_pages(piece, "pdf")
    assert (tmp_path / "pages" / "source.json").read_text() != stamp
    assert (tmp_path / "pages" / "page-001.png").read_bytes() != first


def test_cache_from_before_the_stamp_is_adopted_and_survives_missing_sources(tmp_path):
    r = H.HarnessRunner.from_method(METHOD)
    src = _pdf(tmp_path / "a.pdf", "one")
    piece = _piece(tmp_path, pdf=str(src))
    r.prepare_pages(piece, "pdf")
    (tmp_path / "pages" / "source.json").unlink()
    r.prepare_pages(piece, "pdf")
    assert (tmp_path / "pages" / "source.json").exists()
    src.unlink()  # evicted input: the prepared pages still serve
    pages, _, calls = r.prepare_pages(piece, "pdf")
    assert len(pages) == 1 and calls == []


def test_rejected_photo_makes_no_model_call(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(llm, "complete", lambda *a, **k: called.append(1) or _res())
    r = H.HarnessRunner.from_method(METHOD + "+gate")
    piece = _piece(tmp_path, photos={"kind": "images", "files": [_blank_photo(tmp_path / "p.jpg")]})
    out = r.run(piece, "photo", tmp_path / "w")
    assert out.musicxml is None and out.error.startswith("photo gate: photo 1")
    assert out.extra["gate_rejected"] == [1] and out.cost_usd == 0 and not called
    assert json.loads((tmp_path / "w" / "gate.json").read_text())[0]["ok"] is False
    assert not (tmp_path / "pages" / "pages.json").exists()  # nothing cached: a new photo is looked at again


def test_without_gate_option_the_photo_is_prepared_and_its_verdict_cached(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "complete", lambda *a, **k: _res("upside_down"))
    r = H.HarnessRunner.from_method(METHOD)
    piece = _piece(tmp_path, photos={"kind": "images", "files": [_blank_photo(tmp_path / "p.jpg")]})
    pages, notes, calls = r.prepare_pages(piece, "photo")
    assert len(calls) == 1 and "rotated 180" in notes[0][-1] and r._prep_gate[0]["ok"] is False
    r2 = H.HarnessRunner.from_method(METHOD)
    _, _, calls2 = r2.prepare_pages(piece, "photo")
    assert calls2 == [] and r2._prep_gate == r._prep_gate


def _fake_pipeline(monkeypatch, r, systems=2):
    photo = Image.new("L", (1000, 1000), 255)
    monkeypatch.setattr(r, "prepare_pages", lambda piece, kind: ([photo], [[]], []))
    monkeypatch.setattr(r, "_overview", lambda pages: ({"parts": [{"id": "S"}], "time": "4/4"}, _res()))
    monkeypatch.setattr(r, "_locate", lambda page: ([{"left": 0.0, "right": 1.0, "systems": [
        {"top": 0.1 + 0.3 * k, "bottom": 0.3 + 0.3 * k, "first": k + 1, "staves": 1} for k in range(systems)]}], _res()))


def test_one_failing_system_does_not_cost_the_others(tmp_path, monkeypatch):
    r = H.HarnessRunner.from_method(METHOD + "+norepair")
    _fake_pipeline(monkeypatch, r)

    def transcribe(u, user):
        if u.first == 2:
            raise RuntimeError("model said no")
        u.text = f"m{u.first} | S: C4/1"
    monkeypatch.setattr(r, "_transcribe", transcribe)
    seen = []
    out = r.run({"id": "x"}, "photo", tmp_path, progress=lambda *a: seen.append(a))
    assert out.error is None and out.musicxml.exists()
    assert [f["unit"] for f in out.extra["failed_units"]] == ["p1s2"] and "model said no" in out.extra["failed_units"][0]["error"]
    assert ("read", 2, 2) in seen and seen[0] == ("prepare", 0, 0)


def test_both_readers_report_and_the_share_counts_them_alike(tmp_path, monkeypatch):
    r = H.HarnessRunner.from_method(METHOD + "+norepair")
    _fake_pipeline(monkeypatch, r)
    monkeypatch.setattr(r, "_transcribe", lambda u, user: setattr(u, "text", f"m{u.first} | S: C4/1"))
    r.homr = True
    monkeypatch.setattr(H.homr_mod, "read", lambda p: None)
    seen, counts, shares = [], {}, []

    def progress(stage, done, total):
        seen.append((stage, done, total))
        counts[stage] = (done, total)
        shares.append(api.share_read(counts))
    assert r.run({"id": "x"}, "photo", tmp_path, progress=progress).musicxml.exists()
    assert seen.index(("second", 0, 2)) < seen.index(("read", 0, 2)) and ("second", 2, 2) in seen and ("read", 2, 2) in seen
    assert shares == sorted(shares) and shares[0] == 0 and shares[-1] == 1
    assert api.share_read({"read": (1, 4)}) == 0.25 and api.share_read({"read": (4, 4), "second": (0, 4)}) == 0.5


def test_all_systems_failing_is_an_error_with_the_reason(tmp_path, monkeypatch):
    r = H.HarnessRunner.from_method(METHOD + "+norepair")
    _fake_pipeline(monkeypatch, r)
    monkeypatch.setattr(r, "_transcribe", lambda u, user: (_ for _ in ()).throw(RuntimeError("down")))
    out = r.run({"id": "x"}, "photo", tmp_path)
    assert out.musicxml is None and out.error.startswith("no system could be read") and len(out.extra["failed_units"]) == 2


def test_cancel_and_deadline_stop_before_the_next_call_and_report_the_cost(tmp_path, monkeypatch):
    stop = threading.Event()

    def complete(*a, **k):
        stop.set()  # the first call still finishes, the next one is not started
        return _res(usd=0.02)
    monkeypatch.setattr(llm, "complete", complete)
    r = H.HarnessRunner.from_method(METHOD)
    photo = Image.new("L", (1000, 1000), 255)
    monkeypatch.setattr(r, "prepare_pages", lambda piece, kind: ([photo], [[]], []))
    out = r.run({"id": "x"}, "photo", tmp_path, cancel=stop)
    assert out.musicxml is None and out.extra["stopped"] == "cancelled" and 0.02 <= out.cost_usd <= 0.04
    out = r.run({"id": "x"}, "photo", tmp_path, deadline_s=1e-9)
    assert out.extra["stopped"] == "deadline" and out.cost_usd == 0


def test_a_crash_comes_back_as_a_result_with_cost(tmp_path, monkeypatch):
    n = []

    def complete(*a, **k):
        n.append(1)
        if len(n) > 1:
            raise ValueError("boom")
        return _res(usd=0.05)
    monkeypatch.setattr(llm, "complete", complete)
    r = H.HarnessRunner.from_method(METHOD)
    photo = Image.new("L", (1000, 1000), 255)
    monkeypatch.setattr(r, "prepare_pages", lambda piece, kind: ([photo], [[]], []))  # overview and locate: one call each
    out = r.run({"id": "x"}, "photo", tmp_path)
    assert out.musicxml is None and out.extra.get("crashed") and "boom" in out.error and out.cost_usd == 0.05
    monkeypatch.setattr(llm, "complete", lambda *a, **k: (_ for _ in ()).throw(llm.FatalLLMError("no key")))
    with pytest.raises(llm.FatalLLMError):
        r.run({"id": "x"}, "photo", tmp_path)


def test_runs_side_by_side_do_not_share_state(tmp_path, monkeypatch):
    r = H.HarnessRunner.from_method(METHOD + "+norepair")
    _fake_pipeline(monkeypatch, r, systems=1)
    monkeypatch.setattr(r, "_transcribe", lambda u, user: setattr(u, "text", f"m{u.first} | S: C4/1"))
    r.run({"id": "x"}, "photo", tmp_path, cancel=threading.Event(), deadline_s=100)
    assert r._ledger is None and r._cancel is None and r._deadline is None


def test_split_layout_maps_parts_to_their_lines():
    lines, of = api._split_layout(["Soprano", "Alto", "Bass"], ["Soprano", "Alto 1", "Alto", "Bass 1", "Bass 2", "Bass"], [0, 1, 2])
    assert of == {0: [0], 1: [1, 2], 2: [3, 4, 5]}
    assert [(l["name"], l["part"], l["extra"]) for l in lines][1:4] == [("Alto 1", 1, True), ("Alto", 1, False), ("Bass 1", 2, True)]
    assert api._split_layout(["S", "A"], [], []) == ([], {0: [0], 1: [1]})


def _fake_run(out):
    def run(self, piece, kind, workdir, progress=None, cancel=None, deadline_s=None):
        run.seen = (piece, kind, self.name)
        return out(workdir) if callable(out) else out
    return run


def test_recognize_success(tmp_path, monkeypatch):
    photo = _blank_photo(tmp_path / "p.jpg")

    def out(workdir):
        (workdir / "prediction.musicxml").write_text("<x/>")
        (workdir / "prediction.split.musicxml").write_text("<x/>")
        return RunOutput(workdir / "prediction.musicxml", cost_usd=0.123456, extra={
            "gate": [{"ok": True, "reasons": [], "message": ""}], "gate_rejected": [], "part_names": ["S", "A"],
            "split_part_names": ["S", "A 1", "A"], "split_extra_lines": [0, 1], "second_reading": "ok", "failed_units": [],
            "fixes": ["note"], "uncertain_spots": [{"first": 3, "last": 3, "part": 1, "why": "no second reading", "code": "unread"},
                                                   {"first": 5, "last": 6, "part": None, "why": "page read as a whole", "code": "whole_page"}]})
    run = _fake_run(out)
    monkeypatch.setattr(H.HarnessRunner, "run", run)
    res = api.recognize(photos=[photo], workdir=tmp_path / "job", provider="openrouter")
    assert res.ok and res.complete and res.error is None and res.cost_usd == 0.1235
    assert res.split_musicxml.name == "prediction.split.musicxml"
    assert res.uncertain[0]["split_parts"] == [1, 2] and res.uncertain[1]["split_parts"] == [0, 1, 2]
    piece, kind, name = run.seen
    assert kind == "photo" and name.startswith("harness:openrouter:openai/gpt-6.1-terra:none") and name.endswith("+gate")
    assert piece["cache_dir"] == str((tmp_path / "job").resolve() / "pages") and piece["inputs"]["photos"]["files"] == [str((tmp_path / "p.jpg").resolve())]
    saved = json.loads((tmp_path / "job" / "result.json").read_text())
    assert saved["ok"] and saved["musicxml"].endswith("prediction.musicxml")


@pytest.mark.parametrize("out,kind", [
    (RunOutput(None, error="photo gate: photo 2: too_small", extra={"gate": [{"ok": True}, {"ok": False}], "gate_rejected": [2]}), "photo_rejected"),
    (RunOutput(None, error="cancelled", extra={"stopped": "cancelled"}), "cancelled"),
    (RunOutput(None, error="deadline exceeded", extra={"stopped": "deadline"}), "deadline"),
    (RunOutput(None, error="overview returned no parts", extra={}), "no_score"),
    (RunOutput(None, error="scoretext parse failed: x", extra={}), "unreadable"),
    (RunOutput(None, error="no system could be read: RateLimitError('insufficient_quota')", extra={}), "auth"),
    (RunOutput(None, error="AuthenticationError('bad key')\nTraceback", extra={"crashed": True}), "auth"),
    (RunOutput(None, error="ValueError('boom')\nTraceback", cost_usd=0.2, extra={"crashed": True}), "failed"),
])
def test_recognize_failures_have_a_kind(tmp_path, monkeypatch, out, kind):
    monkeypatch.setattr(H.HarnessRunner, "run", _fake_run(out))
    res = api.recognize(pdf=_pdf(tmp_path / "a.pdf", "x"), workdir=tmp_path / "job")
    assert not res.ok and not res.complete and res.error_kind == kind and res.error
    assert res.cost_usd == round(out.cost_usd, 4) and (tmp_path / "job" / "result.json").exists()
    assert res.error_kind in api.KINDS


def test_recognize_missing_key_and_wrong_arguments(tmp_path, monkeypatch):
    def run(self, *a, **k):
        raise llm.FatalLLMError("credentials missing")
    monkeypatch.setattr(H.HarnessRunner, "run", run)
    res = api.recognize(pdf=_pdf(tmp_path / "a.pdf", "x"), workdir=tmp_path / "job")
    assert res.error_kind == "auth" and "credentials" in res.error
    with pytest.raises(ValueError):
        api.recognize(workdir=tmp_path / "j2")
    with pytest.raises(ValueError):
        api.recognize(pdf=tmp_path / "missing.pdf", workdir=tmp_path / "j3")
    with pytest.raises(ValueError):
        api.recognize(pdf=tmp_path / "a.pdf", photos=[tmp_path / "a.pdf"], workdir=tmp_path / "j4")


# ---- after the review

def test_answers_without_measures_count_as_missing_systems(tmp_path, monkeypatch):
    r = H.HarnessRunner.from_method(METHOD + "+norepair")
    _fake_pipeline(monkeypatch, r, systems=3)
    monkeypatch.setattr(r, "_transcribe", lambda u, user: setattr(u, "text", "" if u.first == 2 else f"m{u.first} | S: C4/1"))
    out = r.run({"id": "x"}, "photo", tmp_path)
    assert out.error is None and out.extra["failed_units"] == [
        {"unit": "p1s2", "first": 2, "last": 2, "after_measure": 1, "error": "no measures in the answer"}]
    monkeypatch.setattr(r, "_transcribe", lambda u, user: setattr(u, "text", "I cannot read this image."))
    out = r.run({"id": "x"}, "photo", tmp_path)
    assert out.musicxml is None and out.error.startswith("no system could be read: no measures")


def test_two_jobs_of_one_runner_keep_their_own_cost_and_cancel(tmp_path, monkeypatch):
    go = threading.Barrier(2, timeout=20)

    def complete(provider, model, system, images, prompt, **k):
        return _res(usd=1.0 if "JOB-A" in prompt else 0.001)
    monkeypatch.setattr(llm, "complete", complete)
    r = H.HarnessRunner.from_method(METHOD + "+norepair")
    photo = Image.new("L", (1000, 1000), 255)
    monkeypatch.setattr(r, "prepare_pages", lambda piece, kind: ([photo], [[]], []))
    monkeypatch.setattr(H.HarnessRunner, "_overview", lambda self, pages: (go.wait() and None, ({"parts": [{"id": "S"}], "time": "4/4"}, self._call("", [], self.tag)))[1])
    monkeypatch.setattr(H.HarnessRunner, "_locate", lambda self, page: ([{"left": 0.0, "right": 1.0, "systems": [
        {"top": 0.1, "bottom": 0.3, "first": 1, "staves": 1}]}], self._call("", [], self.tag)))
    monkeypatch.setattr(H.HarnessRunner, "_transcribe", lambda self, u, user: (u.calls.append(self._call("", [], self.tag)), setattr(u, "text", "m1 | S: C4/1")))
    outs = {}

    def job(tag, cancel):
        rr = __import__("copy").copy(r)
        rr.tag = tag
        outs[tag] = rr.run({"id": tag}, "photo", tmp_path / tag, cancel=cancel)
    stop_b = threading.Event()
    ts = [threading.Thread(target=job, args=("JOB-A", None)), threading.Thread(target=job, args=("JOB-B", stop_b))]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    assert outs["JOB-A"].error is None and outs["JOB-A"].cost_usd == pytest.approx(3.0)
    assert outs["JOB-B"].error is None and outs["JOB-B"].cost_usd == pytest.approx(0.003)
    assert outs["JOB-A"].extra["llm_calls"] == 3 and outs["JOB-B"].extra["llm_calls"] == 3


def test_fatal_error_carries_the_cost_and_recognize_reports_it(tmp_path, monkeypatch):
    n = []

    def complete(*a, **k):
        n.append(1)
        if len(n) > 1:
            raise llm.FatalLLMError("key revoked")
        return _res(usd=0.05)
    monkeypatch.setattr(llm, "complete", complete)
    monkeypatch.setattr(H.HarnessRunner, "prepare_pages", lambda self, piece, kind: ([Image.new("L", (1000, 1000), 255)], [[]], []))
    res = api.recognize(pdf=_pdf(tmp_path / "a.pdf", "x"), workdir=tmp_path / "job", method=METHOD)
    assert res.error_kind == "auth" and res.cost_usd == 0.05 and not res.ok


def test_recognize_through_the_real_run(tmp_path, monkeypatch):
    def complete(provider, model, system, images, prompt, **k):
        seen.append(model)
        if "PARTS" in system or "parts" in system.lower() and not images[0][1][:2] == b"":
            pass
        return _res(usd=0.01)
    seen = []
    monkeypatch.setattr(llm, "complete", complete)
    monkeypatch.setattr(H.HarnessRunner, "_overview", lambda self, pages: ({"parts": [{"id": "S"}, {"id": "A"}, {"id": "S"}], "time": "4/4"}, self._call("", [], "o")))
    monkeypatch.setattr(H.HarnessRunner, "_locate", lambda self, page: ([{"left": 0.0, "right": 1.0, "systems": [
        {"top": 0.1, "bottom": 0.4, "first": 1, "staves": 2}]}], self._call("", [], "l")))
    monkeypatch.setattr(H.HarnessRunner, "_transcribe", lambda self, u, user: (u.calls.append(self._call("", [], "t")),
                        setattr(u, "text", "m1 | S: C5/1 | A: [E4 G4]/1\nm2 | S: D5/1 | A: F4/1")))
    ticks = []
    res = api.recognize(pdf=_pdf(tmp_path / "a.pdf", "x"), workdir=tmp_path / "job", method=METHOD + "+norepair",
                        model=None, progress=lambda *a: ticks.append(a[0]))
    assert res.ok and res.error is None and res.cost_usd == 0.03 and res.second_reading == "off" and not res.complete
    assert res.parts == ["S", "A"]  # the id named twice is one part
    assert [(l["part"], l["extra"]) for l in res.split_parts] == [(0, False), (1, True), (1, False)]
    assert res.split_musicxml is not None and res.split_musicxml.exists() and res.musicxml.exists()
    assert ticks[0] == "prepare" and "read" in ticks and "check" in ticks
    assert res.escalation["reason"] == "pdf" and res.escalation["cells"] == 4 and not res.escalation["suggested"]
    again = api.recognize(pdf=tmp_path / "a.pdf", workdir=tmp_path / "job", method=METHOD + "+norepair")
    assert again.ok and (tmp_path / "job" / "pages" / "source.json").exists()


def test_model_ids_with_colons_and_missing_homr(tmp_path, monkeypatch):
    run = _fake_run(RunOutput(None, error="overview returned no parts", extra={}))
    monkeypatch.setattr(H.HarnessRunner, "run", run)
    monkeypatch.setattr(H.homr_mod, "binary", lambda: "/usr/bin/true")
    api.recognize(pdf=_pdf(tmp_path / "a.pdf", "x"), workdir=tmp_path / "job", provider="openrouter", model="openai/gpt-6.1-terra:nitro")
    assert ":openai/gpt-6.1-terra:nitro:none+" in run.seen[2]
    monkeypatch.setattr(H.homr_mod, "binary", lambda: None)
    res = api.recognize(pdf=tmp_path / "a.pdf", workdir=tmp_path / "job2")
    assert res.error_kind == "setup" and "homr" in res.error and (tmp_path / "job2" / "result.json").exists()
    with pytest.raises(ValueError):
        api.recognize(pdf=tmp_path / "a.pdf", workdir=tmp_path / "j3", method="harness:openai:x:none+nonsense")


def test_error_kinds_for_service_trouble():
    k = lambda e: api._error_kind(RunOutput(None, error=e, extra={}))
    assert k("no system could be read: APIConnectionError('Connection error.')") == "failed"
    assert k("no system could be read: RateLimitError('Error code: 429')") == "failed"
    assert k("no system could be read: APIStatusError('Error code: 402 - Insufficient credits')") == "auth"
    assert k("no system could be read: no measures in the answer") == "unreadable"


def test_stop_passes_through_the_arbiter_and_the_wait_for_the_second_reader(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from scaneval import arbiter
    d = arbiter.Dispute("p1s1", 0, 1, "S", 0, 0, "treble", 0, ["1"], [[28]], [[29]], [[None]], 1)

    def call(*a):
        raise llm.Stopped(True)
    with pytest.raises(llm.Stopped):
        arbiter.decide(d, b"", call)
    r = H.HarnessRunner.from_method(METHOD)
    r._cancel = threading.Event()
    with ThreadPoolExecutor(1) as ex:
        gate = threading.Event()
        fut = ex.submit(gate.wait, 30)
        r._cancel.set()
        with pytest.raises(llm.Stopped):
            r._wait(fut)
        gate.set()


def test_deadline_zero_stops_at_once_and_cached_verdicts_follow_the_gate_version(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "complete", lambda *a, **k: _res())
    r = H.HarnessRunner.from_method(METHOD)
    monkeypatch.setattr(r, "prepare_pages", lambda piece, kind: ([Image.new("L", (1000, 1000), 255)], [[]], []))
    assert r.run({"id": "x"}, "photo", tmp_path / "w", deadline_s=0).extra["stopped"] == "deadline"
    r = H.HarnessRunner.from_method(METHOD)
    piece = _piece(tmp_path, photos={"kind": "images", "files": [_blank_photo(tmp_path / "p.jpg")]})
    r.prepare_pages(piece, "photo")
    assert r._prep_gate is not None
    from scaneval import gate
    monkeypatch.setattr(gate, "VERSION", "gate-next")
    r.prepare_pages(piece, "photo")
    assert r._prep_gate is None  # taken afresh by the run
    (tmp_path / "pages" / "source.json").write_text("{half")  # a stamp cut short: prepared afresh, not a crash
    _, _, calls = r.prepare_pages(piece, "photo")
    assert len(calls) == 1


def test_pages_rendered_by_the_caller_are_read_as_a_pdf(tmp_path, monkeypatch):
    pages = []
    for i in (1, 2):
        Image.new("RGB", (300, 400), (i * 50,) * 3).save(tmp_path / f"page-{i}.png")
        pages.append(tmp_path / f"page-{i}.png")
    run = _fake_run(RunOutput(None, error="stop here"))
    monkeypatch.setattr(H.HarnessRunner, "run", run)
    res = api.recognize(pdf_pages=pages, workdir=tmp_path / "job")
    piece, kind, name = run.seen
    assert kind == "pdf" and "+gate" not in name and res.version == H.HARNESS_VERSION
    got, notes, calls = H.HarnessRunner.from_method(METHOD).prepare_pages(piece, "pdf")
    assert [(im.mode, im.size, im.getpixel((0, 0))) for im in got] == [("L", (300, 400), 50), ("L", (300, 400), 100)] and calls == []
    with pytest.raises(ValueError):
        api.recognize(pdf_pages=pages, pdf=tmp_path / "x.pdf", workdir=tmp_path / "job")


def test_the_command_stops_politely_on_sigterm(tmp_path, monkeypatch):
    import os
    import signal

    from scaneval import cli

    def run(self, piece, kind, workdir, progress=None, cancel=None, deadline_s=None):
        for tick in (("second", 0, 4), ("read", 0, 4), ("read", 2, 4), ("read", 1, 4)):  # threads may report out of order
            progress(*tick)
        os.kill(os.getpid(), signal.SIGTERM)
        assert cancel.wait(5)
        return RunOutput(None, error="cancelled", cost_usd=0.04, extra={"stopped": "cancelled"})
    monkeypatch.setattr(H.HarnessRunner, "run", run)
    old = signal.getsignal(signal.SIGTERM)
    try:
        with pytest.raises(SystemExit):
            cli.main(["recognize", "--photos", _blank_photo(tmp_path / "p.jpg"), "--out", str(tmp_path / "job")])
    finally:
        signal.signal(signal.SIGTERM, old)
    saved = json.loads((tmp_path / "job" / "result.json").read_text())
    assert saved["error_kind"] == "cancelled" and saved["cost_usd"] == 0.04
    assert json.loads((tmp_path / "job" / "progress.json").read_text()) == {"stage": "read", "read": 0.25}
