"""Sanity report on the ground truth: size, structure, encoding software and
internal consistency (measure durations vs time signature, voice ranges)."""

from __future__ import annotations

import re
from collections import Counter
from fractions import Fraction
from pathlib import Path

import music21 as m21

from . import events, manifest

ROOT = manifest.ROOT


def _encoding(path: Path) -> str:
    head = path.read_text(encoding="utf-8", errors="ignore")[:6000]
    soft = re.findall(r"<software>(.*?)</software>", head, re.S)
    return " | ".join(s.strip()[:80] for s in soft)


def measure_duration_issues(score: m21.stream.Score) -> list[str]:
    """Measures whose content does not match the active time signature.

    First/last measures (pickup / final) are allowed to be short."""
    issues = []
    for part in score.parts:
        ms = list(part.getElementsByClass(m21.stream.Measure))
        ts = None
        for i, meas in enumerate(ms):
            if meas.timeSignature is not None:
                ts = meas.timeSignature
            if ts is None:
                continue
            expected = Fraction(ts.barDuration.quarterLength).limit_denominator(960)
            voices = list(meas.voices) or [meas]
            for v in voices:
                content = Fraction(v.highestTime).limit_denominator(960)
                short_ok = i in (0, len(ms) - 1) and content < expected
                if content != expected and not short_ok and content != 0:
                    issues.append(f"{part.partName or part.id} m{meas.number}: {content} vs {expected}")
    return issues


def inspect_piece(p: dict) -> dict:
    path = ROOT / p["ground_truth"]["normalized"]
    score = events.parse(path)
    ev = events.extract(score)
    lyr = sum(1 for pt in ev.parts for m in pt.measures for n in m.notes if n.lyric)
    ranges = {}
    for pt in ev.parts:
        mids = [n.midi for m in pt.measures for n in m.notes if n.midi is not None]
        if mids:
            lo, hi = min(mids), max(mids)
            ranges[pt.name] = f"{m21.pitch.Pitch(midi=lo).nameWithOctave}-{m21.pitch.Pitch(midi=hi).nameWithOctave}"
    dur_issues = measure_duration_issues(score)
    ts = Counter(m.time_sig for pt in ev.parts[:1] for m in pt.measures if m.time_sig)
    ks = Counter(m.key_sig for pt in ev.parts[:1] for m in pt.measures if m.key_sig is not None)
    return {
        "id": p["id"],
        "complexity": p["complexity"],
        "parts": [pt.name for pt in ev.parts],
        "measures": len(ev.parts[0].measures) if ev.parts else 0,
        "notes": ev.n_notes,
        "lyric_notes": lyr,
        "time_sigs": dict(ts),
        "key_sigs": dict(ks),
        "ranges": ranges,
        "encoding": _encoding(path),
        "duration_issues": dur_issues,
    }


def run() -> list[dict]:
    out = []
    for p in manifest.load()["pieces"]:
        try:
            out.append(inspect_piece(p))
        except Exception as e:  # pragma: no cover - report and continue
            out.append({"id": p["id"], "error": repr(e)})
    return out
