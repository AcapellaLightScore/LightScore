"""The interpreter: how a voice sings its line within the piece, as curves over the time of the music. The app
says per note what it reads from the score (src/interpreter.ts there), the voice's model sings each phrase by
itself and knows nothing of it:

  sing: {lead: 0..1 (it carries the melody), weight: -1..1 (how much the note is leant on: phrase, bar, words),
         loud: -1..1 (the printed dynamics, pp..ff), ends: true (a phrase or breath ends with it)}

Made of it: breath, power and tension (render.py's CURVES) and the consonants, straighter notes where a voice
accompanies, and a level: phrases grow and fall, long notes open and close. High notes are loud by themselves,
so every voice is first brought near one level by what it really sings (Voice.place in phrases.py); how far
the melody stands out is the app's, at playback (so a voice on Solo leads at once). Timing is never touched.
Tuned with the owner on one pop arrangement (2026-12-29); how much a voice bears is its `bears` (VOICES)."""
import math

import numpy as np

STEP = 0.02                 # seconds between two points of a curve
COLOURS = ('breath', 'power', 'tension', 'consonants', 'expression')
LEVEL = -20.5               # dB (RMS, at the file's scale): where every voice is brought ...
SHARE = 0.8                 # ... most of the way: what remains is the voice's own
QUIETER, LOUDER = -9.0, 6.0
AROUND = 1.5                # how loud it sings is measured over this many seconds to either side


def check(sing) -> None:
    """Raises ValueError for anything but the fields above."""
    if not isinstance(sing, dict):
        raise ValueError('timeline note: sing must be an object')
    for k in ('lead', 'weight', 'loud'):
        v = sing.get(k, 0)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not (0 if k == 'lead' else -1) <= v <= 1:
            raise ValueError(f'timeline note: sing.{k} from {0 if k == "lead" else -1} to 1')
    if not isinstance(sing.get('ends', False), bool):
        raise ValueError('timeline note: sing.ends true or false')


def smooth(x: np.ndarray, seconds: float, step: float = STEP) -> np.ndarray:
    k = max(1, int(round(seconds / step)))
    w = np.hanning(k + 2)[1:-1]
    return np.convolve(np.pad(x, k, mode='edge'), w / w.sum(), 'same')[k:-k]


def curves(notes: list[dict], bpm: float, bears: float = 1.0) -> dict[str, np.ndarray] | None:
    """What to do with the voice, every STEP seconds from beat 0; None where the app asked for nothing."""
    if not any('sing' in n for n in notes):
        return None
    beat = 60.0 / bpm
    notes = sorted(notes, key=lambda n: n['start'])
    size = int(max(n['start'] + n['dur'] for n in notes) * beat / STEP) + int(2 / STEP)
    lead, weight, loud, swell, fade = (np.zeros(size) for _ in range(5))
    for i, n in enumerate(notes):
        s, a = n.get('sing') or {}, int(n['start'] * beat / STEP)
        until = int(notes[i + 1]['start'] * beat / STEP) if i + 1 < len(notes) else size
        first = a if i else 0
        for curve, name in ((lead, 'lead'), (weight, 'weight'), (loud, 'loud')):
            curve[first:until] = s.get(name, 0)
        seconds, end = n['dur'] * beat, min(size, int((n['start'] + n['dur']) * beat / STEP))
        through = np.linspace(0, 1, max(0, end - a))
        if seconds > 1:                             # a long note opens and closes again
            swell[a:end] = min(1, (seconds - 1) / 1.5 + 0.4) * np.interp(through, [0, 0.55, 1], [-0.5, 0.7, -0.6])
        if s.get('ends') and seconds > 0.6:         # ... and lets go at the phrase's end
            fade[a:end] = np.clip((through - 0.55) / 0.45, 0, 1)
    lead, weight, loud = smooth(lead, 0.6), 1.2 * smooth(weight, 0.25), smooth(loud, 0.3)
    swell, fade = smooth(swell, 0.1), smooth(fade, 0.1)
    given = np.clip(0.65 * weight + 0.45 * swell + 0.5 * loud, -1, 1)
    return {
        'breath': bears * np.clip(-0.25 * given + 0.12 * (1 - lead) + 0.35 * fade, -0.4, 0.5),
        'power': bears * np.clip(0.45 * given, -0.5, 0.5),
        'tension': bears * np.clip(0.5 * given + 0.15 * (2 * lead - 1) - 0.25 * fade, -0.6, 0.6),
        'consonants': 0.45 * lead - 0.2,
        'expression': -0.45 * (1 - lead),
        'level': 1.9 * weight + 1.6 * swell - 1.5 * fade,
    }


def between(curves: dict[str, np.ndarray], start: float, seconds: float) -> dict[str, list[float]]:
    """The colours of one phrase, for the render worker: from `start`, every STEP seconds."""
    t = start + np.arange(int(seconds / STEP) + 2) * STEP
    return {k: [round(float(v), 3) for v in np.interp(t, np.arange(len(curves[k])) * STEP, curves[k])] for k in COLOURS}


def gain(sung: np.ndarray, rate: int, start: float, curves: dict[str, np.ndarray]) -> np.ndarray:
    """The factor for every sample of a phrase as sung (at the file's scale), its first sample `start` s after beat 0."""
    if not len(sung):
        return np.ones(0, np.float32)
    hop = int(rate * STEP)
    power = (np.pad(np.asarray(sung, float), (0, -len(sung) % hop)).reshape(-1, hop) ** 2).mean(1)
    sings = (power > 1e-5).astype(float)            # only where it sings: rests don't make a voice quiet
    reach = int(AROUND / STEP)
    w = np.hanning(2 * reach + 3)[1:-1]
    around = lambda x: np.convolve(np.pad(x, reach), w, 'valid')  # noqa: E731
    heard = around(sings)
    loud = 10 * np.log10(np.where(heard > 1e-3, around(power * sings) / np.maximum(heard, 1e-3), 10 ** (LEVEL / 10)) + 1e-9)
    t = np.arange(len(power)) * STEP + start
    db = smooth(np.clip(SHARE * (LEVEL - loud), QUIETER, LOUDER), 0.5) + np.interp(t, np.arange(len(curves['level'])) * STEP, curves['level'])
    return (10 ** (np.interp(np.arange(len(sung)), np.arange(len(db)) * hop, db) / 20)).astype(np.float32)
