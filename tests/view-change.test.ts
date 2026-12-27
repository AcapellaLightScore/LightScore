import { describe, expect, it, vi } from 'vitest';
import type { NoteEvent } from '../src/score';
import type { Head } from '../src/staffView';
import { between, outOfSight, pairUp, share, type NotePlace } from '../src/viewChange';

// (Places only, no colours: there is no style sheet here to read them from.)
vi.mock('../src/design-system/theme', async (original) => ({ ...(await original<object>()), subscribeTheme: () => () => {} }));

const note = (partId: string, startBeat: number, midi: number, durationBeats = 1) => ({ partId, startBeat, midi, durationBeats }) as NoteEvent;
const head = (n: NoteEvent) => ({ laid: { startBeat: n.startBeat, note: n } }) as unknown as Head;

describe('from the roll to the staves', () => {
  it('finds each bar its own notehead, with swing at another beat and on another staff of its voice', () => {
    const written = [note('S', 0, 60), note('S', 0.5, 60), note('S', 1, 64), note('S', 2, 60), note('P', 0, 60)];
    // As heard: the off-beat a little later; and the piano's notes lie on two staves, not in order.
    const heard = written.map((n) => ({ ...n, startBeat: n.startBeat === 0.5 ? 0.66 : n.startBeat }));
    const pairs = pairUp(
      new Map([['S', heard.filter((n) => n.partId === 'S')], ['P', heard.filter((n) => n.partId === 'P')]]),
      [{ partId: 'S', heads: [head(written[3]), head(written[2])] }, { partId: 'S', heads: [head(written[0]), head(written[1])] }, { partId: 'P', heads: [head(written[4])] }],
    );
    expect(pairs).toHaveLength(5);
    for (const { bar, head: h } of pairs) expect(h.laid.note).toBe(written[heard.indexOf(bar)]);
    expect(pairs.map((p) => p.bar.startBeat)).toEqual([0, 0, 0.66, 1, 2]);
  });

  it('leaves out a voice that is not on the staves', () => {
    const [s, a] = [note('S', 0, 60), note('A', 0, 60)];
    expect(pairUp(new Map([['S', [s]], ['A', [a]]]), [{ partId: 'S', heads: [head(s)] }]).map((p) => p.bar)).toEqual([s]);
  });

  it('starts as the very bar and ends as the very head, whatever their size', () => {
    const at: NotePlace = { x: 500, y: 100, w: 10, h: 8, hollow: false, faint: false };
    for (const w of [7, 40, 1600]) {
      const bar: NotePlace = { x: 100, y: 300, w, h: 14, hollow: false, faint: false };
      expect(between(bar, at, 0, 0)).toMatchObject({ x: 100, y: 300, w, h: 14 });
      const end = between(bar, at, 1, 1);
      expect([end.x, end.y, end.w, end.h].map((v) => Math.round(v * 1e6) / 1e6)).toEqual([500, 100, 10, 8]);
      // First time, then pitch: its length has become a point where it begins, still on its row.
      const point = between(bar, at, 1, 0);
      expect([point.x, point.w, point.y + point.h / 2, point.tilt]).toEqual([500, 10, 307, -0]);
    }
  });

  it('hangs the tones of a voice on one thread, as far as it sings on', () => {
    const notes = [note('S', 0, 60), note('S', 1, 62), note('S', 1, 55), note('S', 2, 64), note('S', 4, 65), note('A', 1, 50)];
    const pairs = pairUp(
      new Map([['S', notes.filter((n) => n.partId === 'S')], ['A', notes.filter((n) => n.partId === 'A')]]),
      ['S', 'A'].map((partId) => ({ partId, heads: notes.filter((n) => n.partId === partId).map(head) })),
    );
    const next = (n: NoteEvent) => pairs.find((p) => p.bar === n)!.next?.bar ?? null;
    expect(next(notes[0])).toBe(notes[1]); // of a chord to the highest
    expect(next(notes[1])).toBe(notes[3]);
    expect(next(notes[2])).toBeNull();
    expect(next(notes[3])).toBeNull(); // a rest: there the voice breathes
    expect(next(notes[5])).toBeNull(); // another voice has a thread of its own
  });

  it('takes along only what both views show, or nearly', () => {
    const place = (x: number, y = 100) => outOfSight({ x, y, w: 20, h: 10 }, 1000, 600, 28);
    expect(place(500)).toBe(0);
    expect(place(-15)).toBe(0); // (still in sight in part)
    expect(place(1100)).toBe(100);
    expect(place(-70)).toBe(50);
    expect(place(500, 700)).toBe(100);
    expect(place(500, 10)).toBe(8); // beneath the ruler
    expect(share(0, 0)).toBe(1);
    expect(share(0, 130)).toBeCloseTo(0.5);
    expect(share(5000, 0)).toBe(0); // zoomed far in there, far out here: it stays with its sheet
  });
});
