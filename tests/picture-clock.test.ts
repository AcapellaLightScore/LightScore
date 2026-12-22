import { expect, test } from 'vitest';
import { PictureClock } from '../src/pictureClock';

/** Plays `seconds` of frames against an audio clock that advances a buffer at a time. */
function play(hz: number, buffer: number, rate: number, seconds = 20, stall = 0) {
  const clock = new PictureClock();
  const step = buffer / rate;
  let seed = 1;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const frames: { step: number; behind: number }[] = [];
  let last = 0;
  for (let i = 0; i < hz * seconds; i++) {
    const frame = i / hz;
    const now = frame + 0.001 + random() * 0.003;
    const heard = now * 1.00002 - (frame > seconds / 2 ? stall : 0);
    const at = clock.heardAt(Math.floor((heard + 0.0013) / step) * step, now, 0.03, frame);
    if (i) frames.push({ step: (at - last - 1 / hz) * 1000, behind: (heard - now + frame - 0.03 - at) * 1000 });
    last = at;
  }
  return frames;
}

test('the picture moves evenly whatever the audio buffer and the frame rate', () => {
  for (const hz of [60, 120]) for (const [buffer, rate] of [[128, 48000], [256, 48000], [512, 44100], [1024, 48000]]) {
    const worst = Math.max(...play(hz, buffer, rate).map((f) => Math.abs(f.step)));
    expect(worst, `${hz} Hz, ${buffer} frames: a step of ${worst.toFixed(2)} ms`).toBeLessThan(0.25);
  }
});

test('it stays with the sound, and finds it again after a short stall', () => {
  for (const stall of [0, 0.03]) {
    const frames = play(60, 512, 48000, 20, stall);
    const worst = Math.max(...frames.slice(-120).map((f) => Math.abs(f.behind)));
    expect(worst, `${worst.toFixed(2)} ms off`).toBeLessThan(2.5);
  }
});

test('a long stall sets it anew at once', () => {
  const clock = new PictureClock();
  clock.heardAt(1, 1, 0, 1);
  expect(clock.heardAt(1.1, 1.3, 0, 1.3)).toBeCloseTo(1.1, 9);
});
