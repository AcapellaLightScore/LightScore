import { expect, test } from 'vitest';
import { Afterglow } from '../src/afterglow';

test('a note is lit while it sounds and fades out in small steps', () => {
  const light = new Afterglow();
  let last = 1;
  let ended = 0;
  for (let beat = 0; beat < 3; beat += 0.03) {
    light.frame(beat, true, 0.6);
    const level = light.level(0.5, 1);
    if (beat < 0.5) expect(level).toBe(0);
    else if (beat < 1) expect(level).toBe(1);
    else {
      expect(last - level).toBeGreaterThanOrEqual(0);
      expect(last - level).toBeLessThan(0.1);
      last = level;
      if (!level) ended ||= beat;
    }
  }
  expect(ended).toBeCloseTo(1.6, 1);
});

test('standing still, only what lies under the reading line is lit', () => {
  const light = new Afterglow();
  light.frame(1, false, 0.6);
  expect(light.level(0, 1)).toBe(0);
  expect(light.level(1, 2)).toBe(1);
});

test('what was not played does not fade after a start, a jump or a loop', () => {
  const light = new Afterglow();
  for (const beat of [4, 20, 8]) {
    light.frame(beat, true, 0.6);
    light.frame(beat + 0.03, true, 0.6);
    expect(light.level(beat - 1, beat)).toBe(0);
    expect(light.level(beat - 1, beat + 0.01)).toBeGreaterThan(0.9);
  }
});
