import { readFileSync } from 'node:fs';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SingingStore, singingKey, singingServiceUrl, stemGatePlan, timelineOf, type Stems } from '../src/singing';
import type { Score } from '../src/score';

// A two-voice fragment: a word over two notes with a melisma, a clap, and a voice without notes.
const score = {
  title: 'Test',
  parts: [{ id: 'P1', name: 'Tenor' }, { id: 'P2', name: 'Bass' }, { id: 'P3', name: 'Empty' }],
  notes: [
    { partId: 'P1', midi: 60, startBeat: 0, durationBeats: 1, lyric: 'Eve', lyricJoin: true, measureNumber: 1 },
    { partId: 'P1', midi: 62, startBeat: 1, durationBeats: 0.5, lyric: 'ning', measureNumber: 1 },
    { partId: 'P1', midi: 64, startBeat: 1.5, durationBeats: 0.5, measureNumber: 1 },
    { partId: 'P2', midi: 48, startBeat: 0, durationBeats: 2, lyric: 'dm', measureNumber: 1 },
    { partId: 'P2', midi: 38, startBeat: 2, durationBeats: 1, unpitched: true, measureNumber: 1 },
  ],
  measures: [],
  slurs: [],
  totalBeats: 4,
  rehearsalMarks: [],
} as unknown as Score;

describe('singing timeline', () => {
  it("sends the played notes per voice: syllables with their joins, melismas without, no claps", () => {
    const tl = timelineOf(score, 90);
    expect(tl.bpm).toBe(90);
    expect(tl.parts.map((p) => p.id)).toEqual(['P1', 'P2']);
    expect(tl.parts[0].notes).toEqual([
      { start: 0, dur: 1, midi: 60, lyric: 'Eve', join: true },
      { start: 1, dur: 0.5, midi: 62, lyric: 'ning', join: false },
      { start: 1.5, dur: 0.5, midi: 64 },
    ]);
    expect(tl.parts[1].notes).toEqual([{ start: 0, dur: 2, midi: 48, lyric: 'dm', join: false }]);
  });

  it('keys a rendering by notes, tempo and key', () => {
    const a = singingKey(timelineOf(score, 90), 0);
    expect(singingKey(timelineOf(score, 90), 0)).toBe(a);
    expect(singingKey(timelineOf(score, 91), 0)).not.toBe(a);
    expect(singingKey(timelineOf(score, 90), -2)).not.toBe(a);
    expect(timelineOf(score, 90, 'en').language).toBe('en');
    expect(singingKey(timelineOf(score, 90, 'en'), 0)).not.toBe(a);
  });
});

describe('singing render service', () => {
  it("is allowed by the app's Content-Security-Policy (connect-src)", () => {
    const source = readFileSync('server/http.server.ts', 'utf8');
    const connect = /connect-src ([^;\n]+);/.exec(source)?.[1].split(' ') ?? [];
    expect(connect).toContain(new URL(singingServiceUrl()).origin);
  });
});

describe('a rendering asked for before a reload', () => {
  // The service as the app sees it: one job (j1) rendering this piece, one (j0) for another piece.
  function service(active: string | null) {
    const posts: Record<string, unknown>[] = [], deleted: string[] = [];
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
    const fetch = vi.fn(async (url: string, init?: RequestInit) => {
      const path = new URL(url).pathname, method = init?.method ?? 'GET';
      if (path === '/v1/health') return json({ ok: true });
      if (path === '/v1/jobs' && method === 'POST') {
        const body = JSON.parse(String(init?.body));
        if (body.dryRun) return json({ key: 'k', estimateSec: 60, cached: false, active });
        posts.push(body);
        return json({ id: active ?? 'j2', key: 'k', estimateSec: 60 }, 202);
      }
      if (path === '/v1/jobs')
        return json([{ id: 'j1', key: 'k', title: 'Test', state: 'running', progress: 0.3 }, { id: 'j0', key: 'o', title: 'Carol', state: 'queued', progress: 0 }]);
      if (method === 'DELETE') {
        deleted.push(path.split('/').pop()!);
        return json({ state: 'cancelled' });
      }
      return json({ state: 'running', progress: 0.3, offsetSec: 0.4, parts: { P1: { name: 'Tenor', state: 'running' } } });
    });
    vi.stubGlobal('fetch', fetch);
    return { posts, deleted };
  }
  const until = async (ok: () => boolean) => {
    for (let i = 0; i < 100 && !ok(); i++) await new Promise((r) => setTimeout(r, 5));
    expect(ok()).toBe(true);
  };
  const ctx = {} as BaseAudioContext;
  afterEach(() => vi.unstubAllGlobals());

  it('is followed again after the reload, and can be cancelled', async () => {
    const fake = service('j1');
    const store = new SingingStore(), timeline = timelineOf(score, 90), key = singingKey(timeline, 0);
    await store.restore(timeline, 0, ctx, 'Test');
    await until(() => store.entry(key)?.progress === 0.3);
    expect(store.entry(key)).toMatchObject({ status: 'rendering' });
    expect(store.entry(key)?.quiet).toBeUndefined();                   // asked for: "ready" is told
    expect(fake.posts.map((p) => p.title)).toEqual(['Test']);
    // j1 is this page's again; j0 is left from before the reload.
    expect((await store.pending()).map((j) => [j.id, j.mine])).toEqual([['j1', true], ['j0', false]]);
    store.cancel(key);
    expect(store.entry(key)?.status).toBe('cancelled');
    await until(() => fake.deleted.includes('j1'));
    expect((await store.pending()).every((j) => !j.mine)).toBe(true);
  });

  it('is not started anew when the service is not rendering it', async () => {
    const fake = service(null);
    const store = new SingingStore(), timeline = timelineOf(score, 90);
    await store.restore(timeline, 0, ctx, 'Test');
    expect(store.entry(singingKey(timeline, 0))).toBeUndefined();
    expect(fake.posts).toEqual([]);
  });
});

describe('a rendering sung phrase by phrase', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('offers each phrase as it comes, keeps the ones it has, and fetches a part kept whole only when it has none', async () => {
    // The service: P1's phrases arrive one per poll; P2 was finished before (kept whole, no phrases).
    const polls = [
      { P1: { name: 'Tenor', state: 'running', segments: [{ start: 0, url: '/s/P1/0' }] } },
      { P1: { name: 'Tenor', state: 'done', url: '/w/P1', segments: [{ start: 0, url: '/s/P1/0' }, { start: 4, url: '/s/P1/1' }] },
        P2: { name: 'Bass', state: 'done', url: '/w/P2', segments: [] } },
    ];
    const fetched: string[] = [];
    let poll = 0;
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const path = new URL(url).pathname;
      if (path === '/v1/jobs' && init?.method === 'POST') return json({ id: 'j9', key: 'k', estimateSec: 5 }, 202);
      if (path === '/v1/jobs/j9') {
        const parts = polls[Math.min(poll, polls.length - 1)];
        poll++;
        return json({ state: poll >= polls.length ? 'done' : 'running', progress: poll / polls.length, offsetSec: 0.4, parts });
      }
      if (path.startsWith('/s/') || path.startsWith('/w/')) fetched.push(path);   // (not another test's polls)
      return new Response(new ArrayBuffer(8));
    }));
    const ctx = { decodeAudioData: async () => ({ duration: 1 }) } as unknown as BaseAudioContext;
    const store = new SingingStore(), timeline = timelineOf(score, 90);
    const seen: (Stems | null)[] = [];
    store.onChange((_k, entry) => seen.push(entry.stems));
    const key = store.start(timeline, 0, ctx, 'Test');
    for (let i = 0; i < 80 && store.entry(key)?.status !== 'ready'; i++) await new Promise((r) => setTimeout(r, 50));
    expect(store.entry(key)?.status).toBe('ready');
    expect(fetched).toEqual(['/s/P1/0', '/s/P1/1', '/w/P2']);
    const firstWithP1 = seen.find((s) => s?.segments.get('P1'))!;
    const final = store.entry(key)!.stems!;
    expect(final.segments.get('P1')!.map((s) => s.start)).toEqual([0, 4]);
    expect(final.segments.get('P1')![0]).toBe(firstWithP1.segments.get('P1')![0]);   // the same phrase object
    expect(final.segments.get('P2')!.map((s) => s.start)).toEqual([0]);
  });

  it('puts the phrases of a further singer under the part that divides', async () => {
    const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
    const part = (id: string, start: number) => ({ name: 'Tenor', state: 'done', url: `/w/${id}`, segments: [{ start, url: `/s/${id}/0` }] });
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const path = new URL(url).pathname;
      if (path === '/v1/jobs' && init?.method === 'POST') return json({ id: 'jd' });
      if (path === '/v1/jobs/jd') return json({ state: 'done', progress: 1, offsetSec: 0.4, balanced: true, parts: { P1: part('P1', 0), 'P1~2': part('P1~2', 0) } });
      return new Response(new ArrayBuffer(8));
    }));
    const note = { start: 0, dur: 1, midi: 60, lyric: 'la' };
    const store = new SingingStore();
    const key = store.start({ bpm: 91, parts: [{ id: 'P1', name: 'Tenor', notes: [note] }, { id: 'P1~2', of: 'P1', name: 'Tenor', notes: [{ ...note, midi: 55 }] }] }, 0, { decodeAudioData: async () => ({ duration: 1 }) } as unknown as BaseAudioContext, 'Test');
    for (let i = 0; i < 80 && store.entry(key)?.status !== 'ready'; i++) await new Promise((r) => setTimeout(r, 50));
    const stems = store.entry(key)!.stems!;
    expect([...stems.segments.keys()]).toEqual(['P1']);
    expect(stems.segments.get('P1')!.map((s) => !!s.under).sort()).toEqual([false, true]);
    expect(stems.balanced).toBe(true);
  });

  it('stopped and taken up again, goes on from the phrases in hand', async () => {
    const fetched: string[] = [];
    let job = 0;
    const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const path = new URL(url).pathname;
      if (path === '/v1/jobs' && init?.method === 'POST') return json({ id: `r${++job}` });
      if (init?.method === 'DELETE') return json({});
      if (path.startsWith('/v1/jobs/r')) {
        const n = path.slice(-1), segments = [{ start: 0, url: `/s/${n}/0` }, { start: 4, url: `/s/${n}/1` }];
        return json({ state: n === '1' ? 'running' : 'done', progress: n === '1' ? 0.5 : 1, offsetSec: 0.4, parts: { P1: { name: 'Tenor', state: 'running', segments: n === '1' ? segments.slice(0, 1) : segments } } });
      }
      if (path.startsWith('/s/')) fetched.push(path);
      return new Response(new ArrayBuffer(8));
    }));
    const ctx = { decodeAudioData: async () => ({ duration: 1 }) } as unknown as BaseAudioContext;
    const store = new SingingStore(), timeline = timelineOf(score, 90);
    const key = store.start(timeline, 0, ctx);
    const until = async (is: () => boolean) => { for (let i = 0; i < 80 && !is(); i++) await new Promise((r) => setTimeout(r, 50)); };
    await until(() => !!store.entry(key)?.stems);
    const first = store.entry(key)!.stems!.segments.get('P1')![0];
    store.cancel(key);
    store.start(timeline, 0, ctx);
    expect(store.entry(key)?.stems?.segments.get('P1')).toEqual([first]);             // there at once
    await until(() => store.entry(key)?.status === 'ready');
    expect(store.entry(key)!.stems!.segments.get('P1')![0]).toBe(first);
    expect(fetched).toEqual(['/s/1/0', '/s/2/1']);                                    // nothing fetched twice
  });
});

describe('where the listener is', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('is sent with the job, and each jump while it is sung', async () => {
    const sent: { path: string; body: Record<string, unknown> }[] = [];
    let polls = 0;
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const path = new URL(url).pathname;
      if (init?.method === 'POST') sent.push({ path, body: JSON.parse(String(init.body)) });
      if (path === '/v1/jobs' && init?.method === 'POST') return json({ id: 'j7', key: 'k', estimateSec: 5 }, 202);
      if (path === '/v1/jobs/j7/listen') return json({ ok: true });
      if (path === '/v1/jobs/j7') return json({ state: ++polls > 3 ? 'done' : 'running', progress: 0.5, offsetSec: 0.4, parts: {} });
      return new Response(new ArrayBuffer(8));
    }));
    const ctx = { decodeAudioData: async () => ({ duration: 1 }) } as unknown as BaseAudioContext;
    const store = new SingingStore(), timeline = timelineOf(score, 90);
    const key = store.start(timeline, 0, ctx, 'Test', 30);                       // beat 30 at 90 bpm: 20 s
    for (let i = 0; i < 20 && !sent.length; i++) await new Promise((r) => setTimeout(r, 10));
    await new Promise((r) => setTimeout(r, 20));
    expect(sent[0]).toMatchObject({ path: '/v1/jobs', body: { from: 20 } });
    store.listen(key, timeline, 60);                                            // jumped to beat 60: 40 s
    store.listen(key, timeline, 60);                                            // the same place: not sent again
    await new Promise((r) => setTimeout(r, 20));
    expect(sent.filter((s) => s.path === '/v1/jobs/j7/listen').map((s) => s.body.at)).toEqual([40]);
    for (let i = 0; i < 80 && store.entry(key)?.status !== 'ready'; i++) await new Promise((r) => setTimeout(r, 50));
    store.listen(key, timeline, 0);                                             // all sung: nothing to tell
    await new Promise((r) => setTimeout(r, 20));
    expect(sent.filter((s) => s.path === '/v1/jobs/j7/listen')).toHaveLength(1);
  });
});

describe('stem gate', () => {
  const note = (startBeat: number, durationBeats: number, lyric?: string, lyricJoin?: boolean) =>
    ({ partId: 'X', midi: 60, startBeat, durationBeats, lyric, lyricJoin, measureNumber: 1 });
  const plan = (notes: object[]) => stemGatePlan({ ...score, notes } as unknown as Score, 'X', (beat) => beat);
  it('closes in rests, opens earlier for a consonant', () => {
    const { open } = plan([note(0, 1, 'oh'), note(3, 1, 'dm')]);
    expect(open.map(([a, b]) => [+a.toFixed(2), +b.toFixed(2)])).toEqual([[-0.04, 1.07], [2.85, 4.07]]);
  });
  it('breaks before each new vowel syllable, not before a consonant, inside a word or a melisma', () => {
    const { open, dips } = plan([note(0, 0.5, 'oh'), note(0.5, 0.5, 'oh'), note(1, 0.5, 'ev', true), note(1.5, 0.5, 'er'), note(2, 0.5), note(2.5, 0.25, 'dm')]);
    expect(open).toHaveLength(1);
    expect(dips).toEqual([{ at: 0.5, vowel: true }, { at: 1, vowel: true }]);
  });
  it('breaks before a vowel syllable only after a vowel, not after a consonant (fürs | er)', () => {
    const { dips } = plan([note(0, 0.5, 'oh,'), note(0.5, 0.5, 'oh'), note(1, 0.5, 'fürs'), note(1.5, 0.5, 'er', true), note(2, 0.5, 'ste'), note(2.5, 0.5, 'la'), note(3, 0.5, 'ah')]);
    expect(dips).toEqual([{ at: 0.5, vowel: true }, { at: 3, vowel: true }]);
    // Städt isch e (written as words of their own): "sch" is no vowel, so no break before the e either.
    expect(plan([note(0, 0.5, 'Städt'), note(0.5, 0.5, 'isch'), note(1, 0.5, 'e')]).dips).toEqual([]);
  });
});
