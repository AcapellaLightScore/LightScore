"""Files in, result out: the one call an app needs.

    from scaneval.api import recognize
    res = recognize(photos=["p1.jpg", "p2.jpg"], workdir="out/job-1")     # or pdf="score.pdf"
    if res.ok: res.musicxml, res.split_musicxml, res.sung_musicxml, res.uncertain ...
    else:      res.error_kind, res.error, res.photos (the photo gate's verdict per photo)

recognize() does not raise for anything that goes wrong on the way (rejected photo, model error,
missing key, cancel, deadline): the Result says what happened and what it cost. It raises only for
wrong arguments. Everything of a job lives in its workdir (prepared pages, system images, logs,
result.json); deleting the folder removes the job. The same call into the same workdir with the
same files reuses the prepared pages; other files are prepared afresh.

A result may suggest a second, closer look (Result.escalation): escalate(workdir) then has a stronger
model re-read the uncertain places of the finished job. It costs extra, so the app asks first:

    if res.escalation["suggested"]:             # photos with many uncertain places
        more = escalate("out/job-1")            # files in out/job-1/escalated/, the first result stays
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

# +structure since 13 Dec 2026: repeats, endings, jumps and every verse, so the sung file comes out in sung order
METHOD = "harness:{provider}:{model}:none+aux=low+tight+crop=2576+warp+homr+structure"
MODELS = {"openai": "gpt-6.1-terra", "openrouter": "openai/gpt-6.1-terra"}
# error_kind: what the app should do
#   photo_rejected  ask for the photos in Result.rejected again (Result.photos has reason and message)
#   no_score        no parts found: the files do not show a score the system can read
#   unreadable      the model's reading could not be turned into notes, or no system could be read
#   auth            key missing or invalid, no credit, model unknown: configuration, not this job
#   cancelled, deadline   stopped by the caller
#   setup           the installation is incomplete (homr not found)
#   failed          anything else (network, rate limit, a crash); Result.error has the details
KINDS = ("photo_rejected", "no_score", "unreadable", "auth", "cancelled", "deadline", "setup", "failed")
_AUTH = ("AuthenticationError", "PermissionDeniedError", "insufficient_quota", "Insufficient credits", "api_key",
         "credentials", "Error code: 401", "Error code: 402", "Error code: 403")
_TRANSPORT = ("APIConnectionError", "APITimeoutError", "RateLimitError", "InternalServerError", "ServiceUnavailableError",
              "OverloadedError", "ConnectError", "ReadTimeout", "TimeoutError", "ConnectionError", "Error code: 5")


@dataclass
class Result:
    ok: bool
    workdir: Path
    musicxml: Path | None = None        # one part per staff, divided places as chords / second voice
    split_musicxml: Path | None = None  # divided voices as lines of their own; None if no voice divides
    # as sung (what the app imports): the split lines (or musicxml if nothing divides) with a syllable on
    # every sung note it can find one for, slurs and extender lines over melismas; None if that failed
    sung_musicxml: Path | None = None
    sung_unresolved: int = 0            # sung notes left without a syllable in sung_musicxml
    parts: list[str] = field(default_factory=list)        # part names in musicxml, by index
    split_parts: list[dict] = field(default_factory=list)  # lines of split_musicxml: {"name", "part", "extra"}
    uncertain: list[dict] = field(default_factory=list)   # {"first", "last", "part", "split_parts", "code", "why"}
    photos: list[dict] = field(default_factory=list)      # photo gate per photo: {"ok", "reasons", "message", ...}
    rejected: list[int] = field(default_factory=list)     # photos the gate does not accept, counted from 1
    second_reading: str = "off"         # "ok" | "off" | "failed: ..." (then nothing vouches for the notes)
    second_reading_systems: list[int] = field(default_factory=list)  # [systems the second reader read, systems]
    # for people who check the result (scaneval.places): where every measure lies on the given pictures and which
    # measures as sung are uncertain; empty if there is no sung file or it could not be worked out
    places: dict = field(default_factory=dict)
    # for laying the original and musicxml beside each other (scaneval.compare); empty like places
    compare: list[dict] = field(default_factory=list)
    # what else was read at the uncertain places, to choose from (scaneval.readings)
    readings: list[dict] = field(default_factory=list)
    # systems missing in the result: {"unit", "first", "last", "after_measure", "error"}; where first is
    # unknown the later measures are numbered on without a gap, after_measure says where the music is missing
    failed_systems: list[dict] = field(default_factory=list)
    complete: bool = False              # ok, second reading ok and no system missing
    error_kind: str | None = None
    error: str | None = None
    # recognize(): is a second look worth it? {"suggested", "reason", "share", "cells_marked", "cells", "systems",
    # "systems_marked", "estimate_usd"} (scaneval.escalate.suggestion). escalate(): what it did: suggested false,
    # reason "done", "changed" [{"measure", "part", "split_parts", "old", "new"}], "systems", "failed", "marks_before", ...
    escalation: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)        # corrections the pipeline applied (English)
    cost_usd: float = 0.0
    seconds: float = 0.0
    version: str = ""                   # the pipeline that made it ("harness-v37")

    def to_json(self) -> dict:
        d = asdict(self)
        for k in ("workdir", "musicxml", "split_musicxml", "sung_musicxml"):
            d[k] = str(d[k]) if d[k] is not None else None
        return d


def _error_kind(out) -> str:
    e, x = out.error or "", out.extra
    if x.get("gate_rejected") and e.startswith("photo gate"):
        return "photo_rejected"
    if x.get("stopped"):
        return x["stopped"]
    if any(k in e for k in _AUTH):
        return "auth"  # also: no credit left
    if any(k in e for k in _TRANSPORT):
        return "failed"  # the service, not the score
    if e.startswith("overview returned no parts"):
        return "no_score"
    if e.startswith(("scoretext parse failed", "no system could be read")):
        return "unreadable"
    return "failed"


def _split_layout(names: list[str], split_names: list[str], extra: list[int]) -> tuple[list[dict], dict[int, list[int]]]:
    """Lines of the split file and, per part of the plain file, the lines that belong to it.
    scaneval.divisi puts a part's extra lines right before the part itself."""
    lines, of = [], {}
    if not split_names:
        return [], {i: [i] for i in range(len(names))}
    k = 0
    for i, n in enumerate(extra):
        of[i] = list(range(k, k + n + 1))
        for j in range(n + 1):
            lines.append({"name": split_names[k] if k < len(split_names) else names[i], "part": i, "extra": j < n})
            k += 1
    return lines, of


def share_read(counts: dict[str, tuple[int, int]]) -> float:
    """How much of the score has been read (0..1): systems done by the model and by the second reader,
    each counting the same. counts: the last (done, total) per stage of recognize(progress=...).
    Repairing and checking come after 1.0 and have no share of their own."""
    known = [counts[s] for s in ("read", "second") if counts.get(s, (0, 0))[1]]
    return sum(d for d, _ in known) / sum(t for _, t in known) if known else 0.0


def recognize(photos: list | None = None, pdf=None, *, pdf_pages: list | None = None, workdir, provider: str = "openai", model: str | None = None,
              gate: bool = True, method: str | None = None, progress=None, cancel=None,
              deadline_s: float | None = None) -> Result:
    """Read a score from phone photos (one page per photo, in order) or from a PDF.

    pdf_pages   instead of pdf: its pages in order, already rendered as images (long side about 4400 px).
                For callers that open uploaded PDFs only in a sandbox of their own
    workdir     folder for this job (created). Use one folder per job.
    provider    "openai" ($OPENAI_API_KEY) or "openrouter" ($OPENROUTER_API_KEY)
    gate        photos only: stop before any model call if a photo is too small or blurred
    progress    callable(stage, done, total); stages: prepare, overview, read, repair, check, and
                second (the second reader, at the same time as read and until check). Called from
                several threads. share_read() turns the calls into one number
    cancel      threading.Event; set it to stop (calls already on their way are finished and paid)
    deadline_s  limit in seconds, checked before every model call
    """
    from . import llm
    from .runners.harness import HARNESS_VERSION, HarnessRunner

    if bool(photos) + bool(pdf) + bool(pdf_pages) != 1:
        raise ValueError("give either photos, pdf or pdf_pages")
    kind = "photo" if photos else "pdf"
    files = [Path(p).resolve() for p in photos or pdf_pages or [pdf]]
    for f in files:
        if not f.is_file():
            raise ValueError(f"no such file: {f}")
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    given = method is not None
    if not given:
        if provider not in MODELS:
            raise ValueError(f"provider must be one of {sorted(MODELS)}")
        method = METHOD.format(provider=provider, model=MODELS[provider])
    elif "pdf=single" in method or not method.startswith("harness:"):
        raise ValueError("method must be a harness method without pdf=single")
    if gate and kind == "photo" and "gate" not in method.split("+"):
        method += "+gate"
    piece = {"id": workdir.name, "cache_dir": str(workdir / "pages"),
             "inputs": {"pdf": [str(f) for f in files] if pdf_pages else str(files[0]) if pdf else None, "scan": None,
                        "photos": {"kind": "images", "files": [str(f) for f in files]} if kind == "photo" else None}}
    t0 = time.perf_counter()
    res = Result(ok=False, workdir=workdir, version=HARNESS_VERSION)
    _clear_escalated(workdir)  # of an earlier job in this folder
    try:
        runner = HarnessRunner.from_method(method)
    except ValueError as e:
        if given and "homr not found" not in str(e):
            raise  # a wrong method string is a wrong argument
        res.error_kind, res.error = "setup", str(e)
        return _finish(res, t0)
    if model and not given:  # not through the method string: model ids may contain ":" (OpenRouter variants)
        runner.name = runner.name.replace(f":{runner.model}:", f":{model}:", 1)
        runner.model = model
    try:
        out = runner.run(piece, kind, workdir, progress=progress, cancel=cancel, deadline_s=deadline_s)
    except llm.FatalLLMError as e:
        res.error_kind, res.error = "auth", str(e)
        res.cost_usd = round(getattr(e, "cost_usd", 0.0), 4)
        return _finish(res, t0)
    x = out.extra
    res.cost_usd = round(out.cost_usd, 4)
    res.photos = x.get("gate", [])
    res.rejected = x.get("gate_rejected", [])
    res.failed_systems = x.get("failed_units", [])
    if out.error or out.musicxml is None:
        res.error_kind, res.error = _error_kind(out), out.error or "no result"
        return _finish(res, t0)
    res.ok, res.musicxml = True, Path(out.musicxml)
    res.parts = x.get("part_names", [])
    res.split_parts, of = _split_layout(res.parts, x.get("split_part_names", []), x.get("split_extra_lines", []))
    split = workdir / "prediction.split.musicxml"
    res.split_musicxml = split if res.split_parts and split.exists() else None
    sung_file = workdir / "prediction.sung.musicxml"
    res.sung_musicxml = sung_file if x.get("sung") and sung_file.exists() else None
    res.sung_unresolved = (x.get("sung") or {}).get("unresolved", 0)
    res.uncertain = _uncertain(x.get("uncertain_spots", []), of)
    res.places, res.compare = _places(res, x.get("sung"))
    res.readings = _readings(res)
    res.second_reading = x.get("second_reading", "off")
    res.second_reading_systems = x.get("second_reading_units") or []
    res.notes = x.get("fixes", [])
    res.complete = res.second_reading == "ok" and not res.failed_systems
    try:
        from . import escalate as esc
        from .runners import harness
        res.escalation = esc.suggestion(workdir, kind, harness.ESCALATE_MODELS["openai"], harness.ESCALATE_CAP_CT / 100)
    except Exception as e:  # noqa: BLE001 - a suggestion less, not a result less
        res.escalation = {"suggested": False, "reason": f"failed: {e!r}"[:200]}
    return _finish(res, t0)


def _uncertain(spots: list[dict], of: dict[int, list[int]]) -> list[dict]:
    every = sorted(i for v in of.values() for i in v)
    return [{"first": s["first"], "last": s["last"], "part": s["part"],
             "split_parts": every if s["part"] is None else of.get(s["part"], []),
             "code": s.get("code", ""), "why": s["why"]} for s in spots]


def _places(res: Result, sung: dict | None) -> tuple[dict, list[dict]]:
    if not res.sung_musicxml:
        return {}, []
    try:
        from . import places
        printed, systems = places.located(res.workdir, res.musicxml)
        return places.find(res.workdir, res.sung_musicxml, res.split_musicxml or res.musicxml,
                           ((sung or {}).get("unfolded") or {}).get("order") or [], res.uncertain,
                           [p["part"] for p in res.split_parts], printed), systems
    except Exception as e:  # noqa: BLE001 - a picture to compare less, not a result less
        res.notes.append(f"places not found: {e!r}"[:200])
        return {}, []


def _readings(res: Result) -> list[dict]:
    if not res.compare:
        return []
    try:
        from . import readings
        return readings.find(res.workdir)
    except Exception as e:  # noqa: BLE001 - nothing to choose from, not a result less
        res.notes.append(f"other readings not found: {e!r}"[:200])
        return []


ESCALATED = "escalated"  # the folder in workdir for the files of escalate()
_OUTPUTS = ("prediction.musicxml", "prediction.split.musicxml", "prediction.sung.musicxml", "result.json")


def _clear_escalated(workdir: Path) -> None:
    """The files an earlier escalate() left: they belong to an earlier reading or to an earlier call."""
    for n in _OUTPUTS:
        (workdir / ESCALATED / n).unlink(missing_ok=True)


def _load(workdir: Path) -> Result:
    """The Result recognize() left in workdir."""
    f = workdir / "result.json"
    if not f.is_file():
        raise ValueError(f"no finished job in {workdir}")
    d = json.loads(f.read_text())
    for k in ("workdir", "musicxml", "split_musicxml", "sung_musicxml"):
        d[k] = Path(d[k]) if d.get(k) else None
    return Result(**{k: v for k, v in d.items() if k in Result.__dataclass_fields__})


def escalate(workdir, *, provider: str = "openai", model: str | None = None, cap_ct: float | None = 15.0,
             progress=None, cancel=None, deadline_s: float | None = None) -> Result:
    """A closer look at the uncertain places of a job recognize() has finished: a stronger model re-reads
    the systems they are in and may change only these places. Costs extra (Result.escalation of the first
    result has the estimate). Give it to the user only on request, for any job, suggested or not.

    The Result is one like recognize()'s, with its files in workdir/escalated/; cost_usd and seconds are
    those of this call. The files and the result.json of the first reading are not touched: if this call
    fails (ok false, error_kind auth, failed, cancelled or deadline), the first result is still the valid
    one. Answers already paid are kept in the job folder: the same call again pays only for what is missing.

    provider, model  as in recognize(); the default model is the one measured (gpt-6.2-sol, effort high)
    cap_ct           estimated cost in US cents at most; the systems with most uncertain places first
                     (None: every system with an uncertain place)
    progress         callable("escalate", done, systems); answers kept from an earlier call are not counted as done
    deadline_s       systems not answered by then keep their first reading
    Raises ValueError for wrong arguments: also a folder without a finished job, or one whose reading
    already contained the escalation (method with +escalate).
    """
    import threading

    from . import escalate as esc
    from . import llm
    from .runners import harness

    if provider not in harness.ESCALATE_MODELS:
        raise ValueError(f"provider must be one of {sorted(harness.ESCALATE_MODELS)}")
    if cap_ct is not None and cap_ct <= 0:
        raise ValueError("cap_ct must be above 0 (None: no cap)")
    workdir = Path(workdir).resolve()
    first = _load(workdir)
    if not first.ok:
        raise ValueError(f"the job in {workdir} has no result ({first.error_kind})")
    if json.loads((workdir / "log.json").read_text()).get("escalation"):
        raise ValueError("the reading of this job was escalated already")
    model = model or harness.ESCALATE_MODELS[provider]
    t0 = time.perf_counter()
    res = Result(**{**first.__dict__, "ok": False, "workdir": workdir, "musicxml": None, "split_musicxml": None,
                    "sung_musicxml": None, "complete": False, "error_kind": None, "error": None, "cost_usd": 0.0,
                    "notes": list(first.notes), "escalation": {"suggested": False, "reason": ""}})
    _clear_escalated(workdir)
    out = workdir / ESCALATED
    out.mkdir(exist_ok=True)
    try:  # what this call will ask: its own cap may be another than the first result's estimate
        total = esc.suggestion(workdir, "photo", model, None if cap_ct is None else cap_ct / 100)["systems"]
    except Exception:  # noqa: BLE001 - only the progress display needs it
        total = first.escalation.get("systems", 0)
    done, lock = 0, threading.Lock()

    def tick():
        if progress is not None:
            progress("escalate", done, total)

    def call(prov, mod, system, images, user, effort="high"):
        nonlocal done
        if cancel is not None and cancel.is_set():
            raise llm.Stopped(True)
        if deadline_s is not None and time.perf_counter() - t0 >= deadline_s:
            raise llm.Stopped(False)
        r = llm.complete(prov, mod, system, images, user, effort=effort, max_tokens=64000,
                         time_limit=harness.ESCALATE_TIME_LIMIT, retries=2)
        with lock:
            done += 1
            tick()
        return r
    tick()
    try:
        text, rep, spots = esc.run_step(workdir, provider, model, "high", call,
                                        cap_usd=None if cap_ct is None else cap_ct / 100)
        res.cost_usd = round(rep["cost_paid_usd"], 4)
        failed = rep["failed"]
        stopped = [f for f in failed if "Stopped:" in f]
        if stopped and cancel is not None and cancel.is_set():
            res.error_kind, res.error = "cancelled", "cancelled"
            return _finish(res, t0, out)
        if failed and len(failed) == rep["systems"]:  # nothing answered: nothing to show for it
            res.error = failed[0]
            res.error_kind = ("deadline" if stopped else "auth" if "FatalLLMError" in failed[0] or
                              any(k in failed[0] for k in _AUTH) else "failed")
            return _finish(res, t0, out)
        more: list[str] = []
        files = harness.rewrite_outputs(workdir, text, out, more)
        res.notes += [n for n in more if n not in res.notes]
    except Exception as e:  # noqa: BLE001 - like recognize(): the Result says what happened
        res.error_kind, res.error = "failed", repr(e)[:500]
        return _finish(res, t0, out)
    res.ok, res.musicxml = True, out / "prediction.musicxml"
    res.parts = files["part_names"]
    res.split_parts, of = _split_layout(res.parts, files["split_part_names"], files["split_extra_lines"])
    split, sung_file = out / "prediction.split.musicxml", out / "prediction.sung.musicxml"
    res.split_musicxml = split if res.split_parts and split.exists() else None
    res.sung_musicxml = sung_file if files["sung"] and sung_file.exists() else None
    res.sung_unresolved = (files["sung"] or {}).get("unresolved", 0)
    res.uncertain = _uncertain(spots, of)
    res.places, res.compare = _places(res, files["sung"])
    res.readings = _readings(res)
    res.complete = res.second_reading == "ok" and not res.failed_systems
    ids = esc.load_job(workdir).part_ids
    log = json.loads((workdir / "escalate" / "changes.json").read_text()) if rep["systems"] else []
    changed = [] if "parse_error" in rep else [
        {"measure": int(c["measure"]), "part": ids.index(c["part"]), "split_parts": of.get(ids.index(c["part"]), []),
         "old": c["old"], "new": c["new"]} for s in log for c in s["changed"]]
    res.escalation = {"suggested": False, "reason": "done", "changed": changed,
                      **{k: rep[k] for k in ("model", "systems", "systems_marked", "cells", "cells_marked", "failed",
                                             "marks_before", "marks_after", "parse_error") if k in rep}}
    if failed:
        res.notes.append(f"escalation: {len(failed)} of {rep['systems']} systems not answered, they keep their reading")
    return _finish(res, t0, out)


def _finish(res: Result, t0: float, folder: Path | None = None) -> Result:
    res.seconds = round(time.perf_counter() - t0, 1)
    try:
        ((folder or res.workdir) / "result.json").write_text(json.dumps(res.to_json(), indent=1, ensure_ascii=False))
    except OSError as e:  # the result itself is worth more than its copy on disk
        res.notes.append(f"result.json not written: {e!r}")
    return res
