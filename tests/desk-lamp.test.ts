// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { DeskLamp } from '../src/deskLamp';

let settled: () => void;
beforeEach(() => {
  vi.stubGlobal('ResizeObserver', class { constructor(run: () => void) { settled = run; } observe() {} });
  document.body.innerHTML = '<div id="page"><ul><li class="song-card ds-library-booklet"></li><li class="song-card ds-library-booklet"></li><li class="song-card ds-library-booklet"></li></ul></div>';
});
afterEach(() => { vi.unstubAllGlobals(); document.documentElement.removeAttribute('style'); document.body.replaceChildren(); });

const box = (el: Element, x: number, y: number, width: number, height: number) => { el.getBoundingClientRect = () => new DOMRect(x, y, width, height); };
const lampAt = () => ['x', 'y'].map((axis) => document.documentElement.style.getPropertyValue(`--ds-desk-lamp-${axis}`));

function table() {
  const page = document.querySelector<HTMLElement>('#page')!;
  const cards = [...page.querySelectorAll<HTMLElement>('.song-card')];
  box(page, 0, 60, 1000, 800);
  cards.forEach((card, i) => box(card, 100 + i * 400, 160, 200, 300));
  return { page, cards, lamp: new DeskLamp(page, page.querySelector('ul')!) };
}

test('one piece lies under the lamp, and less of its light reaches those further away', () => {
  const { page, cards, lamp } = table();
  page.scrollTop = 40;
  lamp.over(cards[0]);
  expect(lampAt()).toEqual(['200px', '266px']);
  expect(cards.map((card) => card.dataset.near)).toEqual(['1.00', '0.35', '0.00']);
  lamp.over(cards[2]);
  expect(cards.map((card) => card.classList.contains('is-under-lamp'))).toEqual([false, false, true]);
  expect(cards.map((card) => card.dataset.near)).toEqual(['0.00', '0.35', '1.00']);
});

test('the light follows its piece when the page is laid out anew, and leaves with it', () => {
  const { cards, lamp } = table();
  lamp.over(cards[1]);
  box(cards[1], 0, 460, 200, 300);
  settled();
  expect(lampAt()).toEqual(['100px', '526px']);
  lamp.over(null);
  expect(lampAt()).toEqual(['', '']);
  expect(document.querySelector('.is-under-lamp')).toBeNull();
});

test('in the index the light lies in the row, not on the cloth behind the sheet', () => {
  const { cards, lamp } = table();
  cards[0].classList.remove('ds-library-booklet');
  lamp.over(cards[0]);
  expect(lampAt()[1]).toBe('-100vh');
});
