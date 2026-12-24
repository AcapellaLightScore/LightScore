import type { ScanSystem } from './scanStrip';

export const SPACE = 12; // units per staff space in everything drawn here
const VEROVIO = 180; // its staff space at scale 100
const LYRICS = 7.5, VERSE = 1.7, DYNAMICS = 4.9; // staff spaces below the middle line

/** Our notes, set so that every measure is as wide as the printed one and every note stands under or beside the printed. */
export interface Notes {
  /** The signs, once: SVG `defs` content that `use` refers to. */
  glyphs: string;
  /** Per system, staff line and measure an SVG fragment; x from the system's first barline, y from the middle line. */
  systems: string[][][];
  /** Per staff line of the score. */
  lines: { part: number; name: string; ruled: number }[];
  /** Per staff line and measure what is written there, to tell apart divided voices that sing the same. */
  written: string[][];
}
interface Syllable { text: string; verse: number }
interface Read { doc: Document; beats: Map<string, number>; syllables: Map<string, Syllable[]>; lines: { part: number; name: string }[]; written: string[][] }

const children = (el: Element, tag: string) => [...el.children].filter((c) => c.localName === tag);
const text = (el: Element, path: string) => el.querySelector(path)?.textContent?.trim() ?? '';

/** Gives every note a name of its own, so that beats and syllables come from the file and only the drawing from Verovio. */
function read(xml: string): Read {
  const doc = new DOMParser().parseFromString(xml, 'application/xml');
  const beats = new Map<string, number>(), syllables = new Map<string, Syllable[]>(), lines: Read['lines'] = [], written: string[][] = [];
  const names = [...doc.querySelectorAll('part-list > score-part > part-name')].map((n) => n.textContent?.trim() ?? '');
  let named = 0;
  [...doc.querySelectorAll('score-partwise > part')].forEach((part, p) => {
    const staves = Math.max(1, ...[...part.querySelectorAll('attributes > staves')].map((s) => Number(s.textContent) || 1)), first = lines.length;
    for (let i = 0; i < staves; i++) { lines.push({ part: p, name: names[p] ?? '' }); written.push([]); }
    // Percussion has no key, whatever the file repeats for all parts.
    if (text(part, 'attributes > clef > sign') === 'percussion') part.querySelectorAll('attributes > key').forEach((k) => k.remove());
    let divisions = 1;
    children(part, 'measure').forEach((measure, m) => {
      let at = 0, before = 0;
      for (let i = 0; i < staves; i++) written[first + i][m] = '';
      for (const el of measure.children) {
        if (el.localName === 'attributes') divisions = Number(text(el, 'divisions')) || divisions;
        const long = (Number(text(el, 'duration')) || 0) / divisions;
        if (el.localName === 'forward') at += long;
        if (el.localName === 'backup') at -= long;
        if (el.localName !== 'note') continue;
        const id = `n${named++}`, grace = children(el, 'grace').length > 0;
        el.setAttribute('id', id);
        if (!children(el, 'chord').length) { before = at; if (!grace) at += long; }
        if (!grace) beats.set(id, before);
        const words = children(el, 'lyric').filter((l) => text(l, 'text')).map((l, verse) => ({ verse, text: text(l, 'text') + (['begin', 'middle'].includes(text(l, 'syllabic')) ? '-' : '') }));
        if (words.length) syllables.set(id, words);
        const line = first + Math.min(staves, Number(text(el, 'staff')) || 1) - 1;
        written[line][m] += [text(el, 'step') || text(el, 'display-step') || 'r', text(el, 'octave') || text(el, 'display-octave'), text(el, 'alter'), long].join() + '|';
      }
    });
  });
  return { doc, beats, syllables, lines, written };
}

const numbers = (s: string | null) => (s?.match(/-?\d+(\.\d+)?/g) ?? []).map(Number);
const where = (use: Element) => numbers(use.getAttribute('transform'));
const kind = (el: Element) => (el.getAttribute('class') ?? '').split(' ')[0];
const escaped = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');
const median = (v: number[]) => [...v].sort((a, b) => a - b)[v.length >> 1];
/** The middle of a note's or rest's head. */
const center = (el: Element) => { const use = el.querySelector('g.notehead use') ?? el.querySelector('use'); return use ? where(use)[0] + 105 : null; };

/** lineOf: per staff line of the score the staff line of `systems[].notes` whose places it takes (null: none known). */
export async function engrave(xml: string, systems: ScanSystem[], lineOf: (line: number) => number | null): Promise<Notes> {
  const [{ default: create }, { VerovioToolkit }] = await Promise.all([import('verovio/wasm'), import('verovio/esm')]);
  const { doc, beats, syllables, lines, written } = read(xml), starts = new Set<number>();
  systems.reduce((at, s) => { starts.add(at); return at + s.numbers.length; }, 0);
  for (const part of doc.querySelectorAll('score-partwise > part')) children(part, 'measure').forEach((m, i) => {
    children(m, 'print').forEach((p) => p.remove());
    if (i && starts.has(i)) { const p = doc.createElement('print'); p.setAttribute('new-system', 'yes'); m.prepend(p); }
  });
  doc.querySelectorAll('part-group,multiple-rest').forEach((el) => el.remove());
  const toolkit = new VerovioToolkit(await create());
  toolkit.setOptions({ pageWidth: 4200, pageHeight: 60000, scale: 100, breaks: 'encoded', header: 'none', footer: 'none', svgViewBox: true, noJustification: true, spacingLinear: 0.3 });
  if (!toolkit.loadData(new XMLSerializer().serializeToString(doc))) throw new Error('engrave');
  const parser = new DOMParser(), glyphs = new Map<string, string>(), ruled = lines.map(() => 5), drawn: string[][][] = [];
  for (let page = 1; page <= toolkit.getPageCount(); page++) {
    const svg = parser.parseFromString(toolkit.renderToSVG(page), 'image/svg+xml');
    for (const g of svg.querySelectorAll('defs > g')) glyphs.set(g.id.split('-')[0], g.innerHTML);
    for (const system of svg.querySelectorAll('g.system')) {
      const printed = systems[drawn.length];
      if (printed) drawn.push(place(system, printed, lineOf, beats, syllables, ruled));
    }
  }
  if (drawn.length !== systems.length || drawn.some((s, i) => s.some((l) => l.length !== systems[i].numbers.length))) throw new Error('engrave');
  return { glyphs: [...glyphs].map(([id, g]) => `<g id="tx-g${id}">${g}</g>`).join(''), systems: drawn, lines: lines.map((l, i) => ({ ...l, ruled: ruled[i] })), written };
}

/** Moves what Verovio drew for one system onto the printed one: signs keep their shape, only the room between them changes. */
function place(system: Element, printed: ScanSystem, lineOf: (line: number) => number | null, beats: Map<string, number>, syllables: Map<string, Syllable[]>, ruled: number[]): string[][] {
  const K = SPACE / VEROVIO, k = K.toFixed(5), lines: string[][] = [], serializer = new XMLSerializer();
  const grid = [0];
  for (const w of printed.widths) grid.push(grid[grid.length - 1] + w * SPACE);
  const measures = [...system.querySelectorAll('g.measure')];
  measures.forEach((measure, mi) => {
    const staves = children(measure, 'g').filter((g) => g.classList.contains('staff')), out = staves.map(() => '');
    const rules = staves.map((s) => children(s, 'path').map((p) => numbers(p.getAttribute('d'))));
    const middle = rules.map((r) => (r.length ? r[(r.length - 1) >> 1][1] : 0));
    rules.forEach((r, i) => { if (r.length) ruled[i] = r.length; });
    const [L, , R] = rules[0]?.[0] ?? [0, 0, 1], left = grid[mi], right = grid[mi + 1] ?? left, last = mi === measures.length - 1;
    // Where the beats stand in Verovio's drawing; the printed place of each leads from there.
    const at = new Map<number, number[]>();
    for (const el of measure.querySelectorAll('g.note,g.rest')) {
      const beat = beats.get(el.id), x = center(el);
      if (beat !== undefined && x !== null) at.set(beat, [...(at.get(beat) ?? []), x]);
    }
    const own = [...at].map(([beat, x]) => [beat, median(x)] as const).sort((a, b) => a[0] - b[0]);
    const maps = staves.map((staff, i) => {
      const line = lineOf(i), mine = (line === null ? undefined : printed.notes[line]?.[mi]) ?? [], all = printed.notes.flatMap((n) => n[mi] ?? []);
      let knots: [number, number][] = [[L, left]];
      for (const [beat, x] of own) {
        const same = (p: [number, number]) => Math.abs(p[0] - beat) < 0.02;
        const to = mine.find(same)?.[1] ?? (all.some(same) ? median(all.filter(same).map((p) => p[1])) : undefined);
        if (to !== undefined) knots.push([x, left + to * (right - left)]);
      }
      if (knots.length === 1 && own.length && mi === 0) knots.push([own[0][1], left + Math.min((right - left) / 2, K * (own[0][1] - L))]);
      knots.push([R, right]);
      knots = knots.filter((p, n) => !n || (p[0] > knots[n - 1][0] && p[1] >= knots[n - 1][1]));
      const x = (v: number) => {
        let n = 1;
        while (n < knots.length - 1 && knots[n][0] < v) n++;
        const [a, b] = [knots[n - 1], knots[n] ?? knots[n - 1]];
        return a[1] + ((b[1] - a[1]) * (v - a[0])) / Math.max(1, b[0] - a[0]);
      };
      const heads = [...staff.querySelectorAll('g.note,g.rest')].map(center).filter((v) => v !== null);
      /** Signs close to a head keep their distance from it. */
      const near = (v: number) => {
        const head = heads.length ? heads.reduce((a, b) => (Math.abs(b - v) < Math.abs(a - v) ? b : a)) : NaN;
        return Math.abs(head - v) < 230 ? x(head) + K * (v - head) : x(v);
      };
      return { x, near };
    });
    const markup = (el: Element) => {
      const copy = el.cloneNode(true) as Element;
      copy.querySelectorAll('title,desc,g.verse').forEach((e) => e.remove());
      for (const e of [copy, ...copy.querySelectorAll('*')]) {
        e.removeAttribute('id');
        if (e.localName !== 'use') continue;
        const id = (e.getAttribute('xlink:href') ?? e.getAttribute('href') ?? '').slice(1).split('-')[0];
        e.removeAttribute('xlink:href');
        e.setAttribute('href', '#tx-g' + id);
      }
      return serializer.serializeToString(copy).replace(/ xmlns(:xlink)?="[^"]*"/g, '');
    };
    /** The staff something belongs to; what stands between two staves belongs to the upper one more readily. */
    const home = (el: Element, y: number) => {
      const i = staves.indexOf(el.closest('g.staff')!), far = (n: number) => (y >= middle[n] ? y - middle[n] : (middle[n] - y) * 1.6);
      return i >= 0 ? i : staves.reduce((best, _, n) => (far(n) < far(best) ? n : best), 0);
    };
    const put = (i: number, content: string, dx: number, y = middle[i], to = 0) => { out[i] += `<g transform="matrix(${k} 0 0 ${k} ${dx.toFixed(1)} ${(to - K * y).toFixed(1)})">${content}</g>`; };
    const walk = (parent: Element) => {
      for (const el of parent.children) {
        const is = kind(el), tag = el.localName;
        if (tag === 'g') {
          if (['barLine', 'mNum', 'grpSym', 'reh', 'verse', 'syl'].includes(is)) continue;
          if (['clef', 'keySig', 'meterSig'].includes(is)) {
            const use = el.querySelector('use'), x = use && where(use)[0], i = home(el, 0);
            // The signs that announce the next line's key stand there anyway.
            if (x !== null && !(last && own.length && x > own[own.length - 1][1])) put(i, markup(el), own.length && x > own[0][1] ? maps[i].near(x) - K * x : left - K * L);
          } else if (is === 'dynam') {
            const use = el.querySelector('use');
            if (use) { const [x, y] = where(use), i = home(el, y); put(i, markup(el), maps[i].near(x) - K * x, y, DYNAMICS * SPACE); }
          } else if (is === 'mRest') {
            const x = center(el);
            if (x !== null) put(home(el, 0), markup(el), (left + right) / 2 + (mi ? 0 : 5 * SPACE) - K * x);
          } else if (['note', 'chord', 'rest'].includes(is) && center(el) !== null) {
            const x = center(el)!, i = home(el, 0), to = maps[i].x(x);
            put(i, markup(el), to - K * x);
            const words = [el, ...el.querySelectorAll('g.note')].map((n) => syllables.get(n.id)).find(Boolean) ?? [];
            for (const w of words) out[i] += `<text class="tx-syllable" x="${to.toFixed(1)}" y="${((LYRICS + w.verse * VERSE) * SPACE).toFixed(1)}">${escaped(w.text)}</text>`;
          } else walk(el);
        } else if (tag === 'use' || tag === 'text') {
          if (tag === 'text' && (!el.textContent?.trim() || /^[-_]$/.test(el.textContent.trim()))) continue;
          const from = tag === 'use' ? el : el.querySelector('[x]') ?? el, [x, y] = tag === 'use' ? where(el) : [Number(from.getAttribute('x')), Number(from.getAttribute('y'))], i = home(el, y);
          put(i, markup(el), maps[i].near(x) - K * x);
        } else if (tag === 'rect') {
          const [x, y, w, h] = ['x', 'y', 'width', 'height'].map((n) => Number(el.getAttribute(n))), i = home(el, y), a = maps[i].near(x), b = maps[i].near(x + w);
          out[i] += `<rect x="${a.toFixed(1)}" y="${(K * (y - middle[i])).toFixed(1)}" width="${Math.max(1, b - a).toFixed(1)}" height="${Math.max(1, h * K).toFixed(1)}"/>`;
        } else if (['path', 'polygon', 'polyline'].includes(tag)) {
          if (parent.classList.contains('staff')) continue; // the staff lines are drawn across the whole system
          const name = tag === 'path' ? 'd' : 'points', d = el.getAttribute(name) ?? '', i = home(el, numbers(d)[1]), curve = /slur|tie|lv/.test(parent.getAttribute('class') ?? '');
          const mapped = (s: string, x: (v: number) => number, y: (v: number) => number) => { let n = 0; return s.replace(/-?\d+(\.\d+)?/g, (v) => (n++ % 2 ? y : x)(Number(v)).toFixed(1)); };
          let moved = mapped(d, curve ? maps[i].x : maps[i].near, (v) => K * (v - middle[i]));
          if (curve && last) { // one that goes on in the next system: at least to the barline
            const xs = numbers(moved).filter((_, n) => n % 2 === 0), a = Math.min(...xs), w = Math.max(...xs) - a;
            if (w > 0 && w < 16) moved = mapped(moved, (v) => a + 6 + ((v - a) * Math.max(8, right - 12 - a)) / w, (v) => v);
          }
          const thick = el.getAttribute('stroke-width'), fill = el.getAttribute('fill') === 'none' ? ' fill="none"' : '';
          out[i] += `<${tag} ${name}="${moved}"${thick ? ` stroke-width="${(Number(thick) * K).toFixed(2)}"` : ''}${fill}/>`;
        }
      }
    };
    walk(measure);
    out.forEach((s, i) => { (lines[i] ??= []).push(s); });
  });
  return lines;
}
