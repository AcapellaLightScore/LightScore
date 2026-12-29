"""The balance: every voice brought near one level, with the shape of its phrases, so that the app can set the
melody apart. It is laid over the finished singing as the app fetches it; what is sung and kept is the same with
and without. The app says per note what it reads from the score (src/balance.ts there):

  sing: {weight: -1..1 (how much the note is leant on: phrase, bar, words), ends: true (a phrase or breath ends)}

High notes are loud by themselves and each voice by its recordings, so the level goes by what is really heard.
How far the melody stands out, and the printed dynamics, are the app's at playback (a voice on Solo leads at once).
Colour (breath, power, tension by the score) was built too and taken out: the owner heard voices turn strange with
it, Alt 1 most of all (2026-12-29)."""
import math

import numpy as np

STEP = 0.02                 # seconds between two points of a curve
LEVEL = -20.5               # dB (RMS, at the file's scale): where every voice is brought ...
SHARE = 0.8                 # ... most of the way: what remains is the voice's own
QUIETER, LOUDER = -9.0, 6.0
AROUND = 1.5                # how loud it sings is measured over this many seconds to either side


def check(sing) -> None:
    """Raises ValueError for anything but the fields above (others are passed over)."""
    if not isinstance(sing, dict):
        raise ValueError('timeline note: sing must be an object')
    v = sing.get('weight', 0)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not -1 <= v <= 1:
        raise ValueError('timeline note: sing.weight from -1 to 1')
    if not isinstance(sing.get('ends', False), bool):
        raise ValueError('timeline note: sing.ends true or false')


def asked(notes: list[dict]) -> bool:
    return any('sing' in n for n in notes)


def smooth(x: np.ndarray, seconds: float, step: float = STEP) -> np.ndarray:
    k = max(1, int(round(seconds / step)))
    w = np.hanning(k + 2)[1:-1]
    return np.convolve(np.pad(x, k, mode='edge'), w / w.sum(), 'same')[k:-k]


def shape(notes: list[dict], bpm: float) -> np.ndarray:
    """How the phrases grow and fall, in dB, every STEP seconds from beat 0."""
    beat = 60.0 / bpm
    notes = sorted(notes, key=lambda n: n['start'])
    size = int(max((n['start'] + n['dur'] for n in notes), default=0) * beat / STEP) + int(2 / STEP)
    weight, swell, fade = (np.zeros(size) for _ in range(3))
    for i, n in enumerate(notes):
        s, a = n.get('sing') or {}, int(n['start'] * beat / STEP)
        until = int(notes[i + 1]['start'] * beat / STEP) if i + 1 < len(notes) else size
        weight[a if i else 0:until] = s.get('weight', 0)
        seconds, end = n['dur'] * beat, min(size, int((n['start'] + n['dur']) * beat / STEP))
        through = np.linspace(0, 1, max(0, end - a))
        if seconds > 1:                             # a long note opens and closes again
            swell[a:end] = min(1, (seconds - 1) / 1.5 + 0.4) * np.interp(through, [0, 0.55, 1], [-0.5, 0.7, -0.6])
        if s.get('ends') and seconds > 0.6:         # ... and lets go at the phrase's end
            fade[a:end] = np.clip((through - 0.55) / 0.45, 0, 1)
    return 2.3 * smooth(weight, 0.25) + 1.6 * smooth(swell, 0.1) - 1.5 * smooth(fade, 0.1)


def gain(sung: np.ndarray, rate: int, start: float, shaped: np.ndarray) -> np.ndarray:
    """What to do with singing (at the file's scale) whose first sample is `start` s after beat 0: dB, every STEP seconds."""
    hop = int(rate * STEP)
    power = (np.pad(np.asarray(sung, np.float32), (0, -len(sung) % hop)).reshape(-1, hop) ** 2).mean(1).astype(float)
    sings = (power > 1e-5).astype(float)            # only where it sings: rests don't make a voice quiet
    reach = int(AROUND / STEP)
    w = np.hanning(2 * reach + 3)[1:-1]
    around = lambda x: np.convolve(np.pad(x, reach), w, 'valid')  # noqa: E731
    heard = around(sings)
    loud = 10 * np.log10(np.where(heard > 1e-3, around(power * sings) / np.maximum(heard, 1e-3), 10 ** (LEVEL / 10)) + 1e-9)
    t = np.arange(len(power)) * STEP + start
    return smooth(np.clip(SHARE * (LEVEL - loud), QUIETER, LOUDER), 0.5) + np.interp(t, np.arange(len(shaped)) * STEP, shaped)


def balanced(sung: np.ndarray, rate: int, start: float, shaped: np.ndarray) -> np.ndarray:
    """The singing with its balance, peaks rounded off as in phrases.py. In pieces: a whole voice is long."""
    from phrases import SCALE, level
    if not len(sung):
        return np.asarray(sung, np.float32)
    factor = 10 ** (gain(sung, rate, start, shaped) / 20)
    hop, out, many = int(rate * STEP), np.empty(len(sung), np.float32), rate * 10
    for a in range(0, len(sung), many):
        piece = np.asarray(sung[a:a + many], np.float32)
        at = np.interp((a + np.arange(len(piece))) / hop, np.arange(len(factor)), factor).astype(np.float32)
        out[a:a + many] = level(piece * at / SCALE)
    return out
