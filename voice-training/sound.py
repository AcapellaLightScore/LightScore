"""A voice's fixed treatment after the singing: so that singers recorded with other microphones and rooms
stand next to each other. Presence, a gentle compressor, and the level that makes up for it. Works on a
phrase at a time, at the file's scale (phrases.SCALE), before the score's dynamics: piano stays piano."""
from __future__ import annotations
import numpy as np

RATE = 44100


def peaking(freq: float, db: float, q: float):
    """A bell filter's coefficients (the RBJ audio EQ cookbook)."""
    a, w = 10 ** (db / 40), 2 * np.pi * freq / RATE
    al, c = np.sin(w) / (2 * q), np.cos(w)
    return np.array([1 + al * a, -2 * c, 1 - al * a]) / (1 + al / a), np.array([1 + al / a, -2 * c, 1 - al / a]) / (1 + al / a)


def equalise(x: np.ndarray, bells) -> np.ndarray:
    n = 1 << int(np.ceil(np.log2(len(x) + RATE // 4)))       # room for the filters to ring out
    z = np.exp(-2j * np.pi * np.arange(n // 2 + 1) / n)
    h = np.ones(len(z), complex)
    for bell in bells:
        b, a = peaking(*bell)
        h *= (b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)
    return np.fft.irfft(np.fft.rfft(x, n) * h, n)[:len(x)]


def compress(x: np.ndarray, threshold: float, ratio: float, knee: float = 6.0, attack: float = 8, release: float = 120) -> np.ndarray:
    """threshold in dB (RMS over 5 ms), attack and release in ms."""
    hop = RATE // 200
    frames = np.pad(x, (0, -len(x) % hop)).reshape(-1, hop)
    loud = 10 * np.log10((frames ** 2).mean(1) + 1e-12)
    level, now = np.empty(len(loud)), -90.0
    up, down = 1 - np.exp(-5 / attack), 1 - np.exp(-5 / release)
    for i, v in enumerate(loud):
        now += (v - now) * (up if v > now else down)
        level[i] = now
    over = np.clip(level - threshold + knee / 2, 0, None)
    over = np.where(over < knee, over ** 2 / (2 * knee), over - knee / 2)
    gain = over * (1 / ratio - 1)
    return x * 10 ** (np.interp(np.arange(len(x)), np.arange(len(loud)) * hop + hop / 2, gain) / 20)


def treat(x: np.ndarray, sound: dict) -> np.ndarray:
    """sound: {'bells': [(Hz, dB, Q), ...], 'threshold': dB, 'ratio': n, 'gain': dB}"""
    if not len(x):
        return x
    y = compress(equalise(np.asarray(x, float), sound['bells']), sound['threshold'], sound['ratio'])
    return (y * 10 ** (sound['gain'] / 20)).astype(np.float32)
