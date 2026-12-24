"""Audiveris (classic OMR) runner, batch CLI.

Variants (method name = "audiveris" + "+post" steps, see audiveris_post.py):
  audiveris                    raw export
  audiveris+merge              + rebuild parts fragmented across systems
  audiveris+merge+tenorclef    + treat G clef in tenor parts as treble-8

Raw Audiveris output is cached per version in benchmark/cache/audiveris-<ver>/
(with the measured OMR time), so post-processing variants don't rerun OMR.
Audiveris may split a book into movements (<name>.mvtN.mxl); post-processing
runs per movement, then movements are concatenated.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .. import inputs, manifest
from .audiveris_post import POSTPROCESSORS
from .base import RunOutput, Runner

DEFAULT_BIN = manifest.ROOT / ".tools.nosync" / "Audiveris.app" / "Contents" / "MacOS" / "Audiveris"


class AudiverisRunner(Runner):
    def __init__(self, binary: str | Path | None = None, ocr_langs: str = "deu+eng",
                 constants: dict[str, str] | None = None, timeout_s: int = 1800,
                 post: list[str] | None = None, use_cache: bool = True):
        self.binary = Path(binary or os.environ.get("AUDIVERIS_BIN", DEFAULT_BIN))
        self.ocr_langs = ocr_langs
        self.constants = constants or {}
        self.timeout_s = timeout_s
        self.post = list(post or [])
        for p in self.post:
            if p not in POSTPROCESSORS:
                raise ValueError(f"unknown post-processor {p!r}; known: {list(POSTPROCESSORS)}")
        self.use_cache = use_cache
        self.name = "+".join(["audiveris", *self.post])
        self._version: str | None = None

    def version(self) -> str:
        if self._version is None:
            out = subprocess.run([str(self.binary), "-batch", "-version"], capture_output=True, text=True, timeout=120)
            m = re.search(r"(\d+\.\d+\.\d+)", out.stdout + out.stderr)
            self._version = m.group(1) if m else "unknown"
        return self._version

    def config(self) -> dict:
        return {"method": self.name, "version": self.version(), "ocr_langs": self.ocr_langs,
                "constants": self.constants, "post": self.post}

    # -------------------------------------------------------------- OMR (cached)

    def _cache_dir(self, piece: dict, kind: str) -> Path:
        tag = f"audiveris-{self.version()}-{self.ocr_langs}"
        if self.constants:
            tag += "-" + "-".join(f"{k.split('.')[-1]}={v}" for k, v in sorted(self.constants.items()))
        return inputs.CACHE / tag / f"{piece['id']}__{kind}"

    def omr(self, piece: dict, kind: str, workdir: Path) -> tuple[list[Path], dict]:
        """Run (or load cached) Audiveris. Returns movement files and meta."""
        cache = self._cache_dir(piece, kind)
        meta_f = cache / "meta.json"
        if self.use_cache and meta_f.exists():
            meta = json.loads(meta_f.read_text())
            return sorted(cache.glob("*.mxl"), key=_mvt_index), meta | {"cached": True}

        src = inputs.as_pdf(piece, kind)
        workdir.mkdir(parents=True, exist_ok=True)
        cmd = [str(self.binary), "-batch", "-transcribe", "-export", "-output", str(workdir),
               "-constant", f"org.audiveris.omr.text.Language.defaultSpecification={self.ocr_langs}"]
        for k, v in self.constants.items():
            cmd += ["-constant", f"{k}={v}"]
        cmd += ["--", str(src)]
        log = workdir / "audiveris.log"
        t0 = time.perf_counter()
        try:
            with log.open("w") as f:
                proc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, timeout=self.timeout_s)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
        omr_s = time.perf_counter() - t0
        text = log.read_text(errors="ignore")
        mxls = sorted(workdir.glob("*.mxl"), key=_mvt_index)
        meta = {"omr_latency_s": omr_s, "returncode": rc, "movements": len(mxls),
                "warnings": len(re.findall(r"\bWARN\b", text)),
                "step_errors": len(re.findall(r"Error in step|Exception", text))}
        cache.mkdir(parents=True, exist_ok=True)
        for f in cache.glob("*.mxl"):
            f.unlink()
        for f in mxls:
            shutil.copy2(f, cache / f.name)
        shutil.copy2(log, cache / "audiveris.log")
        meta_f.write_text(json.dumps(meta, indent=1))
        return sorted(cache.glob("*.mxl"), key=_mvt_index), meta | {"cached": False}

    def seed_cache(self, piece: dict, kind: str, workdir: Path, omr_latency_s: float) -> None:
        """Adopt an earlier (uncached) run's work dir into the cache."""
        cache = self._cache_dir(piece, kind)
        if (cache / "meta.json").exists():
            return
        mxls = sorted(workdir.glob("*.mxl"), key=_mvt_index)
        cache.mkdir(parents=True, exist_ok=True)
        for f in mxls:
            shutil.copy2(f, cache / f.name)
        log = workdir / "audiveris.log"
        text = log.read_text(errors="ignore") if log.exists() else ""
        if log.exists():
            shutil.copy2(log, cache / "audiveris.log")
        (cache / "meta.json").write_text(json.dumps({
            "omr_latency_s": omr_latency_s, "returncode": None, "movements": len(mxls),
            "warnings": len(re.findall(r"\bWARN\b", text)),
            "step_errors": len(re.findall(r"Error in step|Exception", text)), "seeded": True}, indent=1))

    # -------------------------------------------------------------- run

    def run(self, piece: dict, kind: str, workdir: Path) -> RunOutput:
        mxls, meta = self.omr(piece, kind, workdir)
        if not mxls:
            return RunOutput(None, error=f"no MusicXML exported (exit {meta.get('returncode')})",
                             extra=meta, latency_s=meta["omr_latency_s"])
        t0 = time.perf_counter()
        workdir.mkdir(parents=True, exist_ok=True)
        post_info: list[dict] = []
        movements: list[Path] = []
        for k, mxl in enumerate(mxls):
            xml = manifest.extract_musicxml_bytes(mxl)
            for step in self.post:
                xml, info = POSTPROCESSORS[step](xml)
                post_info.append({"movement": k + 1, "step": step, **info})
            f = workdir / f"mvt{k + 1}.musicxml"
            f.write_bytes(xml)
            movements.append(f)
        out = workdir / "prediction.musicxml"
        if len(movements) == 1:
            shutil.copyfile(movements[0], out)
        else:
            _concat_movements(movements, out)
        post_s = time.perf_counter() - t0
        return RunOutput(out, extra=meta | {"post": post_info}, latency_s=meta["omr_latency_s"] + post_s)


def _mvt_index(p: Path) -> int:
    m = re.search(r"\.mvt(\d+)\.mxl$", p.name)
    return int(m.group(1)) if m else 0


def _concat_movements(files: list[Path], out: Path) -> None:
    """Append movements part-by-part (by index). Parts a movement lacks get no
    measures there; the evaluator then counts those notes as missing."""
    import music21 as m21

    scores = [m21.converter.parse(str(p)) for p in files]
    base = scores[0]
    for s in scores[1:]:
        for i, part in enumerate(s.parts):
            if i >= len(base.parts):
                break
            target = base.parts[i]
            last = target.getElementsByClass(m21.stream.Measure).last()
            n = (last.number if last is not None else 0) + 1
            for meas in part.getElementsByClass(m21.stream.Measure):
                meas.number = n
                n += 1
                target.append(meas)
    base.write("musicxml", fp=str(out))
