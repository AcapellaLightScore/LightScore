"""Checks sung recordings before they become training data: format, level, clipping, noise floor,
playback bleeding into the microphone, room reverb. One traffic light per file and a short report.

  python check_recordings.py RECORDINGS_DIR [--out report.md] [--json report.json]

Thresholds are for dry solo singing meant for a singing-voice model: the model learns the room and
the noise too, so both should be far below the voice.
"""
import argparse, json, os, sys
import numpy as np
import soundfile as sf

FRAME = 0.02          # seconds per analysis frame
AUDIO = ('.wav', '.aif', '.aiff', '.flac')


def db(x):
    return 20 * np.log10(np.maximum(x, 1e-9))


def frames_rms(x, sr):
    n = int(FRAME * sr)
    m = len(x) // n
    f = x[: m * n].reshape(m, n)
    return np.sqrt((f ** 2).mean(axis=1)), f


def flatness(frames):
    """Spectral flatness per frame (0 = tonal, 1 = noise)."""
    spec = np.abs(np.fft.rfft(frames * np.hanning(frames.shape[1]), axis=1)) + 1e-12
    # 200 Hz to a third of the band: above mains hum, where instruments and voices carry.
    band = spec[:, 4: spec.shape[1] // 3]
    return np.exp(np.log(band).mean(axis=1)) / band.mean(axis=1)


def runs(mask):
    """(start, end) index pairs of the True runs in a boolean array."""
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def light(value, green, yellow, higher_is_better=True):
    if higher_is_better:
        return 'green' if value >= green else 'yellow' if value >= yellow else 'red'
    return 'green' if value <= green else 'yellow' if value <= yellow else 'red'


def check(path):
    info = sf.info(path)
    x, sr = sf.read(path, dtype='float64', always_2d=True)
    out = {'file': os.path.basename(path), 'seconds': round(len(x) / sr, 1), 'rate': sr, 'channels': x.shape[1], 'format': info.subtype}
    lights = {}
    notes = []
    # Channels: GarageBand writes stereo; a mono voice is the same on both sides.
    if x.shape[1] == 2:
        l, r = x[:, 0], x[:, 1]
        el, er = np.sqrt((l ** 2).mean()), np.sqrt((r ** 2).mean())
        corr = float(np.corrcoef(l, r)[0, 1]) if el > 1e-6 and er > 1e-6 else 0.0
        out['stereo_correlation'] = round(corr, 3)
        if min(el, er) < 0.05 * max(el, er):
            notes.append('Only one channel carries the voice (the other is nearly silent): the louder one is used.')
            x = x[:, [0 if el >= er else 1]]
        elif corr < 0.9:
            notes.append('Left and right differ (stereo effect or two sources?): mixed to mono for the checks.')
    mono = x.mean(axis=1)
    lights['format'] = 'green' if sr >= 44100 and info.subtype in ('PCM_24', 'PCM_32', 'FLOAT', 'DOUBLE') else 'yellow' if sr >= 44100 else 'red'
    if info.subtype == 'PCM_16':
        notes.append('16-bit: fine if the level is good; 24-bit leaves more room.')
    # Clipping: runs of three or more samples at full scale.
    peak = float(np.abs(mono).max())
    full = np.abs(x).max(axis=1) >= 0.999
    clipped = sum(1 for a, b in runs(full) if b - a >= 3)
    out['peak_dbfs'] = round(float(db(peak)), 1)
    out['clipped_runs'] = clipped
    lights['clipping'] = 'green' if clipped == 0 else 'yellow' if clipped <= 3 else 'red'
    # Level and noise floor from 20 ms frames.
    rms, fr = frames_rms(mono, sr)
    level = db(rms)
    floor = float(np.percentile(level, 5))
    voice = float(np.percentile(level, 95))
    out['noise_floor_dbfs'] = round(floor, 1)
    out['voice_level_dbfs'] = round(voice, 1)
    out['signal_to_noise_db'] = round(voice - floor, 1)
    lights['level'] = 'green' if -24 <= voice <= -8 else 'yellow' if -32 <= voice <= -5 else 'red'
    lights['noise'] = light(voice - floor, 45, 35)
    singing = level > voice - 25
    out['singing_seconds'] = round(float(singing.sum() * FRAME), 1)
    # Playback bleeding into the microphone: in the long pauses (intros, solos) only the room should
    # be heard, which is noise; music heard there is tonal (its spectrum has peaks), at any level.
    flat = flatness(fr)
    pause = level < voice - 18
    bleed = []
    for a, b in runs(pause):
        if (b - a) * FRAME < 2.0:
            continue
        seg = level[a:b]
        if np.median(seg) > -62 and np.median(flat[a:b]) < 0.3:
            bleed.append((round(a * FRAME, 1), round(b * FRAME, 1), round(float(np.median(seg)), 1)))
    out['bleed_suspected'] = bleed
    lights['bleed'] = 'green' if not bleed else 'yellow' if len(bleed) <= 1 and bleed[0][2] < -55 else 'red'
    # Room: how fast the sound dies after a phrase ends (dB per second over the first 250 ms).
    slopes = []
    for a, b in runs(singing):
        if (b - a) * FRAME < 0.4 or b + 15 >= len(level):
            continue
        tail = level[b - 1: b + 13]
        if tail[0] - tail.min() < 20:
            continue
        # Only the part of the decay above the floor (where it flattens into the room's noise).
        # The decay ends where the level first reaches that floor; a phrase starting soon after must
        # not count as part of it (it would read as endless reverb).
        below = np.flatnonzero(tail <= max(floor, tail.min()) + 6)
        n = int(below[0]) if len(below) else len(tail)
        if n < 4:
            slopes.append(1000.0)
            continue
        t = np.arange(n) * FRAME
        slopes.append(-np.polyfit(t, tail[:n], 1)[0])
    if slopes:
        s = float(np.median(slopes))
        out['decay_db_per_s'] = round(s, 0)
        out['rt60_estimate_s'] = round(60 / max(s, 1), 2)
        lights['room'] = light(s, 150, 80)
    else:
        lights['room'] = 'yellow'
        notes.append('No clean phrase endings found to judge the room.')
    out['dc_offset'] = round(float(mono.mean()), 5)
    if abs(out['dc_offset']) > 0.005:
        notes.append('DC offset: harmless, removed in processing.')
    order = {'green': 0, 'yellow': 1, 'red': 2}
    out['lights'] = lights
    out['overall'] = max(lights.values(), key=order.get)
    out['notes'] = notes
    return out


SYMBOL = {'green': '🟢', 'yellow': '🟡', 'red': '🔴'}
EXPLAIN = {
    'format': 'Format (44.1 kHz or more, 24-bit)', 'clipping': 'Clipping', 'level': 'Level (loud singing at -24 to -8 dBFS RMS)',
    'noise': 'Noise (voice at least 45 dB above the room)', 'bleed': 'Playback audible in the pauses', 'room': 'Room (dry: sound gone within 0.4 s)',
}


def report(results):
    lines = ['| File | Overall | Format | Clipping | Level | Noise | Playback | Room | Singing |', '|---|---|---|---|---|---|---|---|---|']
    for r in results:
        L = r['lights']
        lines.append(f"| {r['file']} | {SYMBOL[r['overall']]} | {SYMBOL[L['format']]} | {SYMBOL[L['clipping']]} {r['clipped_runs']} | {SYMBOL[L['level']]} {r['voice_level_dbfs']} | "
                     f"{SYMBOL[L['noise']]} {r['signal_to_noise_db']} dB | {SYMBOL[L['bleed']]} {len(r['bleed_suspected'])} | {SYMBOL[L['room']]} {r.get('rt60_estimate_s', '–')} s | {r['singing_seconds']} s |")
    total = sum(r['singing_seconds'] for r in results)
    lines += ['', f'Singing in total: {total / 60:.1f} min of {sum(r["seconds"] for r in results) / 60:.1f} min recorded.', '']
    for r in results:
        extra = list(r['notes'])
        if r['bleed_suspected']:
            extra.append('Playback suspected at ' + ', '.join(f'{a}–{b} s ({d} dBFS)' for a, b, d in r['bleed_suspected']))
        if extra:
            lines.append(f"- **{r['file']}**: " + ' '.join(extra))
    lines += ['', 'Legend: ' + '; '.join(f'{k}: {v}' for k, v in EXPLAIN.items())]
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dir')
    ap.add_argument('--out')
    ap.add_argument('--json')
    a = ap.parse_args()
    files = sorted(os.path.join(root, f) for root, _, fs in os.walk(a.dir) for f in fs if f.lower().endswith(AUDIO))
    if not files:
        sys.exit('no recordings found')
    results = []
    for f in files:
        try:
            r = check(f)
            r['file'] = os.path.relpath(f, a.dir)
            results.append(r)
        except Exception as e:  # a broken file is reported, not fatal
            results.append({'file': os.path.relpath(f, a.dir), 'error': str(e), 'overall': 'red', 'lights': {}, 'notes': [str(e)]})
    ok = [r for r in results if 'error' not in r]
    text = report(ok) + ''.join(f"\n- **{r['file']}**: could not be read ({r['error']})" for r in results if 'error' in r)
    if a.out:
        open(a.out, 'w').write(text + '\n')
    if a.json:
        json.dump(results, open(a.json, 'w'), indent=1)
    print(text)


if __name__ == '__main__':
    main()
