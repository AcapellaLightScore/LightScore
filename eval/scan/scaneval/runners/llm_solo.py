"""LLM solo: one vision-LLM call per piece. All pages in, the whole score out as
ScoreText (scaneval/scoretext.py), converted to MusicXML deterministically.
No tools, no retries, no self-checks: that is the job of the later harness.

Method name: "llm:<provider>:<model>[:<effort>]", e.g. "llm:openai:gpt-6-astra:high"
or "llm:anthropic:claude-opus-5-5:high".
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .. import inputs, llm, scoretext
from .base import RunOutput, Runner

PROMPT_VERSION = "solo-v3"  # v2: male voices in treble sound 8vb; v3: absolute pitches incl. key signature, no early stop

SYSTEM = f"""You are an expert music engraver transcribing choral (a cappella) sheet music into a
machine-readable notation with complete accuracy. Every pitch, rhythm, tie and lyric syllable
matters: singers will rehearse from your transcription.

{scoretext.SPEC}
Rules:
- Transcribe every measure of the piece, in order, for every sung voice. Never summarize,
  abbreviate or skip repeated passages; write repeats out exactly as printed (do not expand
  repeat signs that are not written out).
- The output is expected to be long (several hundred lines for a big score is normal); there is
  no length limit. Never stop early, never leave notes like "incomplete" or "not transcribed".
  If a passage is hard to read, write your best reading and continue to the final measure.
- Use the measure numbers printed in the score where visible; otherwise count from 1
  (a pickup measure counts as measure 1 unless the score numbers it 0).
- One part per sung voice, top to bottom. If two voices share a staff, split them into
  separate parts (e.g. S and A); if they sing in unison, give both parts the notes.
- Ignore piano reductions, chord symbols, rehearsal marks and fingerings.
- Before writing the output, check that every measure's durations add up to the time
  signature in every part.
- Output only the ScoreText inside one ```scoretext code block, nothing after it."""

USER = ("Transcribe the attached score ({n} page images, in order) into ScoreText. "
        "The images may be photos with perspective distortion, shadows or handwritten "
        "markings; transcribe the printed music.")


class LLMSoloRunner(Runner):
    def __init__(self, provider: str = "anthropic", model: str = "claude-opus-5-5", effort: str = "high",
                 long_edge: int = 2576, dry_run: bool = False):
        self.provider, self.model, self.effort = provider, model, effort
        self.long_edge = long_edge
        self.dry_run = dry_run
        self.name = f"llm:{provider}:{model}:{effort}"

    def config(self) -> dict:
        return {"method": "llm-solo", "provider": self.provider, "model": self.model, "effort": self.effort,
                "long_edge": self.long_edge, "prompt_version": PROMPT_VERSION, "format": "scoretext-v1"}

    def run(self, piece: dict, kind: str, workdir: Path) -> RunOutput:
        workdir.mkdir(parents=True, exist_ok=True)
        images = inputs.page_images(piece, kind, self.long_edge)
        user = USER.format(n=len(images))
        size_mb = sum(len(b) for _, b in images) * 4 / 3 / 1e6  # base64
        if self.dry_run:
            (workdir / "request.json").write_text(json.dumps(
                {"system": SYSTEM, "user": user, "pages": len(images), "payload_mb": round(size_mb, 1)}, indent=1))
            return RunOutput(None, error="dry run", extra={"pages": len(images), "payload_mb": round(size_mb, 1)})
        t0 = time.perf_counter()
        res = llm.complete(self.provider, self.model, SYSTEM, images, user, effort=self.effort)
        latency = time.perf_counter() - t0
        (workdir / "response.txt").write_text(res.text)
        extra = {"pages": len(images), "payload_mb": round(size_mb, 1), "served_by": res.model,
                 "stop_reason": res.stop_reason, **res.meta}
        tokens = {"input": res.input_tokens, "output": res.output_tokens,
                  "cache_read": res.cache_read_tokens, "cache_write": res.cache_write_tokens}
        if res.stop_reason in ("refusal", "max_tokens") and not res.text.strip():
            return RunOutput(None, cost_usd=res.cost_usd, tokens=tokens, error=f"stop_reason={res.stop_reason}",
                             extra=extra, latency_s=latency)
        out = workdir / "prediction.musicxml"
        try:
            rep = scoretext.to_musicxml(res.text, out)
        except Exception as e:  # unparseable even for the tolerant parser
            return RunOutput(None, cost_usd=res.cost_usd, tokens=tokens, error=f"scoretext parse failed: {e!r}",
                             extra=extra, latency_s=latency)
        extra |= {"measures": rep.measures, "bad_tokens": len(rep.bad_tokens), "bad_lines": len(rep.bad_lines),
                  "duration_mismatches": len(rep.duration_mismatches), "bad_token_samples": rep.bad_tokens[:10]}
        return RunOutput(out, cost_usd=res.cost_usd, tokens=tokens, extra=extra, latency_s=latency)
