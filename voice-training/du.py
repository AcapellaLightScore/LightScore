#!/usr/bin/env python3
"""The app's starting tones in Frederick's voice: one "du" per semitone (MIDI 34-72), as public/samples/du/d<midi>.mp3
of the app (src/startTones.ts). The repository is public, the voice private: the files go to the private bucket
(starttones/), and serve.sh puts them on this computer.

  python du.py score DIR              writes DIR/0.txt ... 2.txt for render.py (--speaker bass), one after another
  python du.py cut DIR OUT            cuts DIR/0.wav ... 2.wav into OUT, checks pitch, evens out loudness and starts
"""
import os
import subprocess
import sys
import numpy as np

LOW, HIGH, PARTS, TONE, REST = 34, 72, 3, 3.6, 1.0
NAMES = 'C C# D D# E F F# G G# A A# B'.split()
ONSET = 0.07      # s
LOUD = -18.0      # LUFS of the held vowel


def tones(part):
    return list(range(LOW, HIGH + 1))[part::PARTS]


def pitch(x, rate, near):
    """The pitch in Hz: the autocorrelation's peak within a tritone of `near`."""
    n = 1 << 17
    ac = np.fft.irfft(np.abs(np.fft.rfft(x[:n // 2] * np.hanning(len(x[:n // 2])), n)) ** 2)
    lo, hi = int(rate / near / 1.41), int(rate / near * 1.41)
    k = lo + int(np.argmax(ac[lo:hi]))
    a, b, c = ac[k - 1:k + 2]
    return rate / (k + (a - c) / (2 * (a - 2 * b + c)))


def loudness(x, rate):
    import soundfile as sf
    import tempfile
    with tempfile.NamedTemporaryFile(suffix='.wav') as f:
        sf.write(f.name, x, rate, format='WAV', subtype='FLOAT')
        err = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', f.name, '-af', 'ebur128', '-f', 'null', '-'],
                             capture_output=True, text=True).stderr
    return float(err.rsplit('I:', 1)[1].split()[0])


def cut(src, out):
    import soundfile as sf
    from scipy.signal import resample
    os.makedirs(out, exist_ok=True)
    for part in range(PARTS):
        wav, rate = sf.read(os.path.join(src, f'{part}.wav'))
        for i, midi in enumerate(tones(part)):
            at = 0.4 + i * (TONE + REST)          # render.py starts with 0.4 s of silence
            x = wav[int(max(0, at - 0.2) * rate):int((at + TONE - 0.1) * rate)]
            env = np.sqrt(np.convolve(x ** 2, np.ones(220) / 220, 'same'))
            # Every vowel begins ONSET after the file's start (the "d" before it), so the tones come evenly.
            vowel = int(np.argmax(env > 0.5 * np.median(env[int(0.7 * rate):int(2.7 * rate)])))
            start = vowel - int(ONSET * rate)
            x = np.concatenate([np.zeros(max(0, -start)), x[max(0, start):]])
            x[:int(0.008 * rate)] *= np.linspace(0, 1, int(0.008 * rate))
            hz = 440 * 2 ** ((midi - 69) / 12)
            cents = 1200 * np.log2(pitch(x[int(0.4 * rate):], rate, hz) / hz)
            x = resample(x, int(round(len(x) * 2 ** (cents / 1200))))
            held = x[int(0.4 * rate):int(2.4 * rate)]
            left = 1200 * np.log2(pitch(held, rate, hz) / hz)
            x = x * 10 ** ((LOUD - loudness(held, rate)) / 20)
            peak = np.abs(x).max()
            fade = int(0.05 * rate)
            x[-fade:] *= np.linspace(1, 0, fade)
            print(f'd{midi}: {cents:+.0f} -> {left:+.1f} cents, vowel was at {1000 * vowel / rate:.0f} ms, peak {peak:.2f}, {len(x) / rate:.2f} s')
            assert peak < 0.99, 'too loud: lower LOUD'
            sf.write(os.path.join(src, 'one.wav'), x, rate)
            subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', os.path.join(src, 'one.wav'), '-ac', '1',
                            '-b:a', '96k', os.path.join(out, f'd{midi}.mp3')], check=True)


if __name__ == '__main__':
    if sys.argv[1] == 'score':
        for p in range(PARTS):
            with open(os.path.join(sys.argv[2], f'{p}.txt'), 'w') as f:
                f.write('de 60\n' + ''.join(f'du  {NAMES[m % 12]}{m // 12 - 1}  {TONE}\nrest  {REST:g}\n' for m in tones(p)))
    else:
        cut(sys.argv[2], sys.argv[3])
