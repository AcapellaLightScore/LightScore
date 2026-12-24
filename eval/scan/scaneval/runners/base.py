"""Common runner interface. Every method (Audiveris, Audiveris+LLM, LLM solo,
harness) implements `Runner.run(piece, kind, workdir) -> RunOutput`; the
benchmark driver handles timing, saving, evaluation and logging."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class RunOutput:
    musicxml: Path | None  # None = runner failed
    cost_usd: float = 0.0
    tokens: dict = field(default_factory=dict)
    questions: int = 0
    error: str | None = None
    extra: dict = field(default_factory=dict)  # runner-specific diagnostics
    latency_s: float | None = None  # set when the runner knows better than wall time (e.g. cached OMR)


class Runner:
    name: str = "base"

    def config(self) -> dict:
        """Everything that defines this setup (goes into config_hash)."""
        return {"method": self.name}

    def run(self, piece: dict, kind: str, workdir: Path) -> RunOutput:  # pragma: no cover
        raise NotImplementedError
