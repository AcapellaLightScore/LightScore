"""Phone boundaries in sung audio from a known phone sequence: CTC forced alignment with a
multilingual phoneme recogniser (facebook/wav2vec2-xlsr-53-espeak-cv-ft, Apache-2.0, espeak IPA).

The recogniser was trained on speech; for singing it is used only to place a sequence that is
already known (the lyrics, sung as written), which it does well enough to cut and label training
segments. Where it is unsure, the score per phone says so and the segment is flagged for review.

CTC marks each phone with a short spike; a sung phone lasts from its own spike to the next one,
except where the voice stops (a rest, a breath): those gaps become SP/AP.
"""
from dataclasses import dataclass
import json, os
import numpy as np
import torch
import torchaudio
from transformers import Wav2Vec2ForCTC

MODEL = 'facebook/wav2vec2-xlsr-53-espeak-cv-ft'
RATE = 16000
STRIDE = 0.02            # seconds per CTC frame
# CTC spikes come late: on hand-labelled sung takes (Lem corpus) the median onset error was 45-53 ms
# before and 18 ms after moving every boundary 40 ms earlier (85 % within 50 ms, 94 % within 100 ms).
LAG = 0.04
# Tokens whose sounds the recogniser does not keep apart for these singers (see Aligner.emissions).
# Only tokens no other phone is written with may take on others: ʁ and ɐ are German-only here.
SAME_SOUND = {'ʁ': ('r', 'ɾ', 'ʀ'), 'ɐ': ('ɾ', 'r', 'ə', 'ɐɐ')}


@dataclass
class Span:
    phone: str
    start: float
    end: float
    score: float          # mean log-probability of its spike frames (0 = certain, below -3 = unsure)


class Aligner:
    def __init__(self, model: str = MODEL, threads: int | None = None):
        if threads:
            torch.set_num_threads(threads)
        self.model = Wav2Vec2ForCTC.from_pretrained(model).eval()
        path = os.path.join(model, 'vocab.json') if os.path.isdir(model) else None
        if path is None:
            from huggingface_hub import hf_hub_download
            path = hf_hub_download(model, 'vocab.json')
        self.vocab: dict[str, int] = json.load(open(path, encoding='utf-8'))
        self.blank = self.vocab['<pad>']

    def emissions(self, audio: np.ndarray, rate: int, window: float = 20.0, overlap: float = 2.0) -> torch.Tensor:
        """Log-probabilities per 20 ms frame (T, V), computed in overlapping windows (long songs)."""
        x = torch.from_numpy(audio.astype(np.float32))
        if rate != RATE:
            x = torchaudio.functional.resample(x, rate, RATE)
        total = int(np.ceil(len(x) / RATE / STRIDE))
        out = torch.full((total, len(self.vocab)), -1e4)
        hop = window - 2 * overlap
        start = 0.0
        while True:
            a = int(max(0.0, start - overlap) * RATE)
            b = min(len(x), int((start + hop + overlap) * RATE))
            seg = x[a:b]
            seg = (seg - seg.mean()) / (seg.std() + 1e-7)
            with torch.inference_mode():
                logits = self.model(seg[None]).logits[0]
            lp = torch.log_softmax(logits, dim=-1)
            # Keep the middle of each window (the edges see less context).
            f0 = int(round(a / RATE / STRIDE))
            keep_from = int(round(start / STRIDE))
            keep_to = min(total, int(round((start + hop) / STRIDE))) if b < len(x) else total
            for f in range(keep_from, keep_to):
                i = f - f0
                if 0 <= i < len(lp):
                    out[f] = lp[i]
            if b >= len(x):
                break
            start += hop
        # The model yields a frame less than the audio's length rounded up: those last frames are silence.
        empty = (out > -1e4 + 1).sum(dim=1) == 0
        out[empty, self.blank] = 0.0
        # Sounds the model hears as one of several tokens (a German R is heard as r or ɾ as often as
        # as ʁ, the vocalised R after a long vowel as ɾ): their token scores as the sum of all of them.
        for token, alike in SAME_SOUND.items():
            ids = [self.vocab[t] for t in (token, *alike) if t in self.vocab]
            if token in self.vocab and len(ids) > 1:
                out[:, self.vocab[token]] = torch.logsumexp(out[:, ids], dim=1)
        return out

    def tokens(self, phone_tokens: list[list[str]]) -> list[list[int]]:
        return [[self.vocab[t] for t in tok] for tok in phone_tokens]

    def align(self, emissions: torch.Tensor, phones: list[str], phone_tokens: list[list[str]]) -> list[Span]:
        """Places `phones` (each written as one or more recogniser tokens) on the emissions."""
        ids = self.tokens(phone_tokens)
        flat = [t for tok in ids for t in tok]
        owner = [i for i, tok in enumerate(ids) for _ in tok]
        targets = torch.tensor([flat], dtype=torch.int32)
        frames, scores = torchaudio.functional.forced_align(emissions[None], targets, blank=self.blank)
        frames, scores = frames[0], scores[0]
        spans = torchaudio.functional.merge_tokens(frames, scores, blank=self.blank)
        assert len(spans) == len(flat), (len(spans), len(flat))
        first: dict[int, int] = {}
        last: dict[int, int] = {}
        sc: dict[int, list[float]] = {}
        for k, s in enumerate(spans):
            p = owner[k]
            first.setdefault(p, s.start)
            last[p] = s.end
            sc.setdefault(p, []).append(float(s.score))
        out = []
        for p, name in enumerate(phones):
            start = max(0.0, first[p] * STRIDE - LAG)
            end = max(start + STRIDE, (first[p + 1] * STRIDE - LAG) if p + 1 < len(phones) else (last[p] + 1) * STRIDE)
            out.append(Span(name, start, end, float(np.mean(sc[p]))))   # forced_align scores are log-probabilities
        # The spike's own end, for finding where the voice stops (see voiced_end).
        for p, s in enumerate(out):
            s.spike_end = (last[p]) * STRIDE  # type: ignore[attr-defined]
        return out


def voiced_end(span: Span, level_db: np.ndarray, frame: float, floor_db: float) -> float:
    """Where the sound of a phone fades out before the next phone: the last frame above the floor."""
    a = int(span.start / frame)
    b = int(span.end / frame)
    seg = level_db[a:b]
    above = np.flatnonzero(seg > floor_db)
    if not len(above):
        return span.start + frame
    return min(span.end, (a + above[-1] + 1) * frame)
