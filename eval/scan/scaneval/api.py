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
    # systems missing in the result: {"unit", "first", "last", "after_measure", "error"}; where first is
    # unknown the later measures are numbered on without a gap, after_measure says where the music is missing
    failed_systems: list[dict] = field(default_factory=list)
    complete: bool = False              # ok, second reading ok and no system missing
    error_kind: str | None = None
    error: str | None = None
    notes: list[str] = field(default_factory=list)        # corrections the pipeline applied (English)
    cost_usd: float = 0.0
    seconds: float = 0.0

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


def recognize(photos: list | None = None, pdf=None, *, workdir, provider: str = "openai", model: str | None = None,
              gate: bool = True, method: str | None = None, progress=None, cancel=None,
              deadline_s: float | None = None) -> Result:
    """Read a score from phone photos (one page per photo, in order) or from a PDF.

    workdir     folder for this job (created). Use one folder per job.
    provider    "openai" ($OPENAI_API_KEY) or "openrouter" ($OPENROUTER_API_KEY)
    gate        photos only: stop before any model call if a photo is too small or blurred
    progress    callable(stage, done, total); stages: prepare, overview, read, repair, check
    cancel      threading.Event; set it to stop (calls already on their way are finished and paid)
    deadline_s  limit in seconds, checked before every model call
    """
    from . import llm
    from .runners.harness import HarnessRunner

    if bool(photos) == bool(pdf):
        raise ValueError("give either photos or pdf")
    kind = "photo" if photos else "pdf"
    files = [Path(p).resolve() for p in photos] if photos else [Path(pdf).resolve()]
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
             "inputs": {"pdf": str(files[0]) if kind == "pdf" else None, "scan": None,
                        "photos": {"kind": "images", "files": [str(f) for f in files]} if kind == "photo" else None}}
    t0 = time.perf_counter()
    res = Result(ok=False, workdir=workdir)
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
    every = sorted(i for v in of.values() for i in v)
    res.uncertain = [{"first": s["first"], "last": s["last"], "part": s["part"],
                      "split_parts": every if s["part"] is None else of.get(s["part"], []),
                      "code": s.get("code", ""), "why": s["why"]} for s in x.get("uncertain_spots", [])]
    res.second_reading = x.get("second_reading", "off")
    res.second_reading_systems = x.get("second_reading_units") or []
    res.notes = x.get("fixes", [])
    res.complete = res.second_reading == "ok" and not res.failed_systems
    return _finish(res, t0)


def _finish(res: Result, t0: float) -> Result:
    res.seconds = round(time.perf_counter() - t0, 1)
    try:
        (res.workdir / "result.json").write_text(json.dumps(res.to_json(), indent=1, ensure_ascii=False))
    except OSError as e:  # the result itself is worth more than its copy on disk
        res.notes.append(f"result.json not written: {e!r}")
    return res
