// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { HouseLight } from '../src/houseLight';

let room: HTMLElement;
let light: HouseLight;
const dark = () => room.dataset.house === 'down';
beforeEach(() => { vi.useFakeTimers(); room = document.createElement('div'); light = new HouseLight(room); });
afterEach(() => vi.useRealTimers());

test('it goes down once music plays, and comes back only after some rest', () => {
  light.playing(true);
  expect(dark()).toBe(false);
  vi.advanceTimersByTime(200);
  expect(dark()).toBe(true);
  light.playing(false);
  vi.advanceTimersByTime(4000);
  expect(dark()).toBe(true);
  vi.advanceTimersByTime(1000);
  expect(dark()).toBe(false);
});

test('stopping and starting again in rehearsal leaves it alone', () => {
  light.playing(true);
  vi.advanceTimersByTime(200);
  const turned = vi.fn();
  new MutationObserver(turned).observe(room, { attributes: true });
  for (let i = 0; i < 5; i++) {
    light.playing(false);
    vi.advanceTimersByTime(3000);
    light.playing(true);
    vi.advanceTimersByTime(3000);
  }
  expect(dark()).toBe(true);
  expect(turned).not.toHaveBeenCalled();
});

test('being told twice that it is quiet does not make it wait longer', () => {
  light.playing(true);
  vi.advanceTimersByTime(200);
  light.playing(false);
  vi.advanceTimersByTime(3000);
  light.playing(false);
  vi.advanceTimersByTime(1600);
  expect(dark()).toBe(false);
});

test('after the end it comes back sooner, and at once when one leaves', () => {
  light.playing(true);
  vi.advanceTimersByTime(200);
  light.playing(false, true);
  vi.advanceTimersByTime(1300);
  expect(dark()).toBe(false);
  light.playing(true);
  light.up();
  vi.advanceTimersByTime(1000);
  expect(dark()).toBe(false);
});
