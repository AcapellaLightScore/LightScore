// @vitest-environment jsdom
import { expect, test, vi } from 'vitest';
import { applyEdits, eventsByNote, notate, ScanEdits, type Where } from '../src/scan-edit';
import { tr } from '../src/i18n';
import { changesOf, EditsSaver, portions } from '../src/scanSave';
import { changeName, spokenPitch } from '../src/scanFix';

/** "C4/4 F#4/8. r/2" with a syllable after a colon; "(" ties to the next note, ")" from the one before. 12 parts to a quarter. */
const TYPE: Record<string, string> = { 1: 'whole', 2: 'half', 4: 'quarter', 8: 'eighth', 16: '16th' };
function notes(line: string, voice = '1') {
  return line.split(' ').filter(Boolean).map((t) => {
    const [, stop, name, base, dot, tie, word] = /^(\)?)(r|[A-G][#b]?\d)\/(\d+)(\.?)(\(?)(?::(.*))?$/.exec(t)!, long = (48 / Number(base)) * (dot ? 1.5 : 1);
    const pitch = name === 'r' ? '<rest/>' : `<pitch><step>${name[0]}</step>${name.length > 2 ? `<alter>${name[1] === '#' ? 1 : -1}</alter>` : ''}<octave>${name.at(-1)}</octave></pitch>`;
    return `<note>${pitch}<duration>${long}</duration>${stop ? '<tie type="stop"/>' : ''}${tie ? '<tie type="start"/>' : ''}<voice>${voice}</voice><type>${TYPE[base]}</type>${dot ? '<dot/>' : ''}${stop || tie ? `<notations>${stop ? '<tied type="stop"/>' : ''}${tie ? '<tied type="start"/>' : ''}</notations>` : ''}${word ? `<lyric number="1"><syllabic>${word.endsWith('-') ? 'begin' : 'single'}</syllabic><text>${word.replace('-', '')}</text></lyric>` : ''}</note>`;
  }).join('');
}
const score = (parts: string[][], fifths = 0) => new DOMParser().parseFromString(`<score-partwise version="4.0"><part-list>${parts.map((_, i) => `<score-part id="P${i}"><part-name>V${i}</part-name></score-part>`).join('')}</part-list>${parts.map((ms, i) => `<part id="P${i}">${ms.map((m, n) => `<measure number="${n + 1}">${n ? '' : `<attributes><divisions>12</divisions><key><fifths>${fifths}</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time></attributes>`}${m.startsWith('<') ? m : notes(m)}</measure>`).join('')}</part>`).join('')}</score-partwise>`, 'application/xml');
/** What a measure of a file sounds like. */
const heard = (doc: Document, part: number, measure: number) => [...doc.querySelectorAll('score-partwise > part')[part].querySelectorAll(':scope > measure')[measure].querySelectorAll(':scope > note')].map((n) => {
  const t = (q: string) => n.querySelector(q)?.textContent ?? '', alter = Number(t('pitch > alter'));
  return (n.querySelector('rest') ? 'r' : t('step') + (alter > 0 ? '#' : alter < 0 ? 'b' : '') + t('octave')) + '/' + Number(t('duration')) / 12 + (n.querySelector('tie[type=start]') ? '(' : '') + (t('text') ? ':' + t('text') : '');
}).join(' ');
const at = (measure: number, part = 0, voice = '1'): Where => ({ measure, part, staff: '1', voice });
const now = (edits: ScanEdits, w: Where) => edits.show(w).map((n) => (n.rest ? 'r' : n.pitches.join('+')) + '/' + n.length).join(' ');
const written = (edits: ScanEdits, make: () => Document) => { const doc = make(); applyEdits(doc, doc, edits.edits.cells, (i) => i, (m) => m); return doc; };

test('a pitch follows the key and what stands before it in the measure; what it is tied to follows', () => {
  const make = () => score([['E4/4 F#4/4 C4/2(', ')C4/2 E4/2']], 1), edits = new ScanEdits(make());
  expect(edits.move(at(0), 0, 0, 1)).toBe(true); // E up to F, sharp in G major
  expect(edits.move(at(0), 2, 0, 1)).toBe(true);
  expect(now(edits, at(0))).toBe('F#4/4 F#4/4 D4/2');
  expect(now(edits, at(1))).toBe('D4/2 E4/2');
  const doc = written(edits, make);
  expect(heard(doc, 0, 0)).toBe('F#4/1 F#4/1 D4/2(');
  expect(heard(doc, 0, 1)).toBe('D4/2 E4/2');
  // A sign holds until the barline: the same note later on follows and shows none of its own.
  expect(edits.sign(at(0), 0, 0, 0)).toBe(true);
  expect(now(edits, at(0))).toBe('F4/4 F4/4 D4/2');
  expect(written(edits, make).querySelectorAll('measure:first-of-type accidental')).toHaveLength(1);
});
test('only the note one changes changes; a measure that does not add up says so and is kept once it does', () => {
  const edits = new ScanEdits(score([['C4/4:la D4/4 E4/2']])), w = at(0);
  edits.setLength(w, 0, '4.');
  expect([now(edits, w), edits.off(w), edits.open.length]).toEqual(['C4/4. D4/4 E4/2', 5040, 1]);
  expect(edits.edits.cells).toEqual([]); // not kept, not heard
  expect(edits.drawn).toHaveLength(1);
  expect(edits.mends(w, 0)).toEqual([{ kind: 'shorter', event: 1, pitch: 'D4' }]);
  edits.mend(w, 0, edits.mends(w, 0)[0]);
  expect([now(edits, w), edits.off(w), edits.edits.cells.length]).toEqual(['C4/4. D4/8 E4/2', 0, 1]);
  edits.setLength(w, 0, '4');
  expect(edits.edits.cells[0].notes[0].length).toBe('4.'); // the last state that added up
  expect(edits.mends(w, 0).map((m) => m.kind)).toEqual(['note', 'rest', 'longer']);
  edits.mend(w, 0, { kind: 'note' });
  expect(now(edits, w)).toBe('C4/4 C4/8 D4/8 E4/2');
  for (let i = 0; i < 4; i++) edits.undo();
  expect(now(edits, w)).toBe('C4/4 D4/4 E4/2');
  expect(edits.edits).toEqual({ cells: [], settled: [] });
  expect([edits.canUndo, edits.open]).toEqual([false, []]);
});
test('the last note made too long still gets a way out: what stands before it gives way', () => {
  const edits = new ScanEdits(score([['C4/2 D4/4 E4/4']])), w = at(0);
  edits.setLength(w, 2, '2');
  expect(edits.mends(w, 2)).toEqual([{ kind: 'shorter', event: 0, pitch: 'C4' }, { kind: 'gone', event: 1, pitch: 'D4' }]);
  edits.mend(w, 2, edits.mends(w, 2)[1]);
  expect([now(edits, w), edits.off(w)]).toEqual(['C4/2 E4/2', 0]);
});
test('a note that was not read can be put in: it shares the time of the one beside it, or fills what is missing', () => {
  const edits = new ScanEdits(score([['C4/4:la D4/4 E4/2'], ['r/1', 'C4/1']])), w = at(0);
  edits.add(w, 1);
  expect([now(edits, w), edits.mends(w, 1).map((m) => m.kind)]).toEqual(['C4/4 D4/4 D4/4 E4/2', ['halve', 'shorter', 'gone']]);
  edits.mend(w, 1, { kind: 'halve' });
  expect([now(edits, w), edits.off(w)]).toEqual(['C4/4 D4/8 D4/8 E4/2', 0]);
  edits.remove(w, 0, 0);
  expect(edits.off(w)).toBe(-10080);
  edits.add(w, 0, true);
  expect([now(edits, w), edits.off(w)]).toEqual(['D4/4 D4/8 D4/8 E4/2', 0]);
  // A rest becomes a note where the nearest one stands.
  edits.toggleRest(at(0, 1), 0);
  expect(now(edits, at(0, 1))).toBe('C4/1');
});
const bowed = (doc: Document) => [...doc.querySelectorAll('note')].map((n) => { const s = [...n.querySelectorAll('slur')].map((x) => (x.getAttribute('type') === 'start' ? '(' : ')') + x.getAttribute('number')).join(''), t = [...n.querySelectorAll('tied')].map((x) => (x.getAttribute('type') === 'start' ? '=' : '|')).join(''); return (n.querySelector('step')?.textContent ?? 'r') + s + t; }).join(' ');
test('a bow leads from note to note: a tie between equal neighbours, otherwise a slur', () => {
  const make = () => score([['C4/2 C4/2', 'D4/2 E4/2']]), edits = new ScanEdits(make()), spot = (measure: number, event: number) => ({ ...at(measure), event });
  expect(edits.bow(spot(0, 0), spot(0, 1))).toMatchObject({ tie: true });
  const slur = edits.bow(spot(0, 1), spot(1, 1))!;
  expect(slur).toMatchObject({ tie: false, from: { measure: 0, event: 1 }, to: { measure: 1, event: 1 } });
  expect(bowed(written(edits, make))).toBe('C= C(1| D E)1');
  expect(edits.bow(spot(0, 1), spot(1, 1))).toBeNull(); // there already
  expect(edits.canBow(spot(1, 1), spot(0, 0))).toBe(false);
  // Another end, then none, then both steps back.
  const moved = edits.bow(spot(0, 1), spot(1, 0), slur)!;
  expect(bowed(written(edits, make))).toBe('C= C(1| D)1 E');
  edits.removeBow(moved);
  edits.removeBow(edits.bows(0)[0]);
  expect([bowed(written(edits, make)), edits.edits.cells]).toEqual(['C C D E', []]);
  edits.undo(); edits.undo(); edits.undo();
  expect(edits.bows(0).map((b) => b.tie)).toEqual([true, false]);
  expect(edits.changes).toMatchObject([{ measure: 0, kinds: ['bow'] }, { measure: 1, kinds: ['bow'] }]);
  // Past the last note only at the very end.
  expect([edits.canBow(spot(0, 0), null), edits.canBow(spot(1, 1), null)]).toEqual([false, true]);
  expect(edits.bow(spot(1, 1), null)).toMatchObject({ tie: false, to: null });
  expect(bowed(written(edits, make))).toBe('C= C(1| D E)1(2');
});
test('bows that were read can be moved and go wherever the measures are sung', () => {
  const slurred = (line: string, from: number, to: number) => { let i = -1; return notes(line).replace(/<voice>1<\/voice><type>\w+<\/type>/g, (m) => { i++; return m + (i === from || i === to ? `<notations><slur type="${i === from ? 'start' : 'stop'}" number="1"/></notations>` : ''); }); };
  const head = '<attributes><divisions>12</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>', measure = slurred('C4/4 D4/4 E4/4 F4/4', 0, 1);
  const printed = () => score([[head + measure, 'G4/1']]), edits = new ScanEdits(printed()), [read] = edits.bows(0);
  expect(read).toMatchObject({ tie: false, from: { event: 0 }, to: { event: 1 } });
  edits.bow(read.from, { ...at(0), event: 3 }, read);
  const sung = score([[head + measure, 'G4/1', measure, 'G4/1']]);
  applyEdits(sung, printed(), edits.edits.cells, (i) => i, (m) => m % 2);
  expect(bowed(sung)).toBe('C(1 D E F)1 G C(1 D E F)1 G');
  // Into the next measure, twice.
  edits.bow(read.from, { ...at(1), event: 0 }, edits.bows(0)[0]);
  const again = score([[head + measure, 'G4/1', measure, 'G4/1']]);
  applyEdits(again, printed(), edits.edits.cells, (i) => i, (m) => m % 2);
  expect(bowed(again)).toBe('C(1 D E F G)1 C(1 D E F G)1');
  // A note that goes takes its slur along; one that comes back brings it.
  edits.undo(); edits.undo();
  edits.toggleRest(at(0), 1);
  expect([edits.bows(0), bowed(written(edits, printed))]).toEqual([[], 'C r E F G']);
});
test('a syllable can be held on over the notes after it', () => {
  const make = () => score([['C4/2:la D4/2:li']]), edits = new ScanEdits(make());
  edits.setWord(at(0), 0, '1', 'lu_');
  edits.setWord(at(0), 1, '1', '');
  const lyric = written(edits, make).querySelectorAll('lyric');
  expect([lyric.length, lyric[0].querySelector('text')?.textContent, lyric[0].querySelector('extend')?.getAttribute('type')]).toEqual([1, 'lu', 'start']);
});
test('what is corrected on the page is sung every time, in each divided line, by the voices that share the words', () => {
  const printed = () => score([['C4/2:la D4/2', 'E4/1:lu'], ['C3/2 D3/2', 'E3/1']]);
  const edits = new ScanEdits(printed());
  edits.move(at(0), 0, 0, 2);
  edits.setWord(at(0), 0, '1', 'lo-');
  // Sung: measure 1 twice; the lower voice has the words copied to it.
  const sung = score([['C4/2:la D4/2', 'E4/1:lu', 'C4/2:la D4/2'], ['C3/2:la D3/2', 'E3/1:lu', 'C3/2:la D3/2']]);
  applyEdits(sung, printed(), edits.edits.cells, (i) => i, (m) => [0, 1, 0][m]);
  expect([0, 1, 2].map((m) => heard(sung, 0, m))).toEqual(['E4/2:lo D4/2', 'E4/4:lu', 'E4/2:lo D4/2']);
  expect([0, 1, 2].map((m) => heard(sung, 1, m))).toEqual(['C3/2:lo D3/2', 'E3/4:lu', 'C3/2:lo D3/2']);
  // A place without a printed measure stays alone.
  const alone = score([['C4/2 D4/2']]);
  applyEdits(alone, printed(), edits.edits.cells, () => null, () => null);
  expect(heard(alone, 0, 0)).toBe('C4/2 D4/2');
});
test('of two voices on one staff only the changed one changes, also where each is a line of its own', () => {
  const measure = notes('E4/2 F4/2', '1') + '<backup><duration>48</duration></backup>' + notes('C4/2 D4/2', '2'), printed = () => score([[`<x/>${measure}`.replace('<x/>', '')]]);
  const edits = new ScanEdits(printed());
  expect(edits.voicesIn(0, 0).map((v) => v.voice)).toEqual(['1', '2']);
  edits.move(at(0, 0, '2'), 1, 0, -2);
  expect(heard(written(edits, printed), 0, 0)).toBe('E4/2 F4/2 C4/2 B3/2');
  const lines = score([['E4/2 F4/2'], ['C4/2 D4/2']]);
  applyEdits(lines, printed(), edits.edits.cells, () => 0, (m) => m);
  expect([heard(lines, 0, 0), heard(lines, 1, 0)]).toEqual(['E4/2 F4/2', 'C4/2 B3/2']);
});
test('another reading can take the place of ours and ours its place again; words stay with their notes', () => {
  const make = () => score([['C4/4:la D4/4:lu E4/2:li']]), edits = new ScanEdits(make()), other = { measure: 0, part: 0, notes: [['4', 'C4'], ['8', 'D4'], ['8', 'F4'], ['2', 'E4']] as [string, string][] };
  expect(edits.readings([other, { ...other, notes: [['4', 'C4']] }, { ...other, measure: 1 }], 0)).toEqual([other]);
  expect(edits.reads(other)).toBe(false);
  edits.take(0, 0, other);
  expect(edits.reads(other)).toBe(true);
  expect(heard(written(edits, make), 0, 0)).toBe('C4/1:la D4/0.5:lu F4/0.5 E4/2:li');
  edits.take(0, 0, null);
  expect(edits.edits.cells).toEqual([]);
});
test('a place is settled and opened again; corrections of another score are left out; notes lead back to their place', () => {
  const doc = score([['C4/2 D4/2']]), edits = new ScanEdits(doc, { cells: [{ ...at(7), notes: [{ from: 0, pitches: ['C4'] }] }], settled: [0] });
  expect(edits.edits).toEqual({ cells: [], settled: [0] });
  edits.settle(0, false);
  expect(edits.isSettled(0)).toBe(false);
  doc.querySelectorAll('note').forEach((n, i) => n.setAttribute('id', 'n' + i));
  expect(eventsByNote(doc, (n) => n.id).get('n1')).toEqual({ ...at(0), event: 1, head: 0 });
});
test('only what changed is sent, in small requests; a failed one is tried again', async () => {
  const cell = (measure: number, pitch: string) => ({ ...at(measure), notes: [{ from: 0, pitches: [pitch] }] }), none = { cells: [], settled: [] };
  const a = { cells: [cell(0, 'C4'), cell(1, 'C4')], settled: [1] }, b = { cells: [cell(1, 'D4')], settled: [2] };
  expect(changesOf(a, b)).toEqual({ cells: [cell(1, 'D4'), { ...cell(0, 'C4'), notes: [] }], settled: [2], unsettled: [1] });
  const many = portions(changesOf(none, { cells: Array.from({ length: 400 }, (_, i) => cell(i, 'C4')), settled: [3] }));
  expect(many.length).toBeGreaterThan(1);
  expect(many.flatMap((p) => p.cells)).toHaveLength(400);
  for (const p of many) expect(JSON.stringify(p).length).toBeLessThan(16000);
  vi.useFakeTimers();
  const sent: unknown[] = [], told: boolean[] = [];
  let fail = true;
  const saver = new EditsSaver(none, async (c) => { if (fail) throw new Error('offline'); sent.push(c); }, (f) => told.push(f), 100);
  saver.push(a);
  await vi.advanceTimersByTimeAsync(150);
  expect([sent.length, told, saver.pending]).toEqual([0, [true], true]);
  fail = false;
  await vi.advanceTimersByTimeAsync(9000);
  expect(sent).toEqual([changesOf(none, a)]);
  expect([told, saver.pending]).toEqual([[true, false], false]);
  vi.useRealTimers();
});
test('what was changed is said against what was read, also after it was kept and opened again', () => {
  const make = () => score([['E4/4:la F4/4 G4/4 A4/4', 'C4/2 C4/2']]), said = (edits: ScanEdits, w: Where) => new ScanEdits(make(), edits.edits).differences(w).map(changeName);
  const edits = new ScanEdits(make());
  expect(said(edits, at(0))).toEqual([]);
  edits.move(at(0), 0, 0, 1);
  edits.setWord(at(0), 0, '1', 'lu');
  edits.toggleRest(at(0), 3);
  expect(said(edits, at(0))).toEqual([tr('insteadOf', { a: 'E', b: 'F' }), tr('wordInstead', { a: 'la', b: 'lu' }), tr('insteadOf', { a: 'A', b: tr('rest') })]);
  expect(said(edits, at(1))).toEqual([]);
  const others = new ScanEdits(make());
  for (let i = 0; i < 7; i++) others.move(at(1), 0, 0, 1);
  expect(said(others, at(1))).toEqual([tr('higherThanRead', { a: 'C' })]);
  others.reset(1);
  others.bow({ ...at(0), event: 1 }, { ...at(0), event: 2 });
  expect(said(others, at(0))).toEqual([tr('slurAdded')]);
  others.reset(0);
  others.add(at(0), 1, false);
  others.mend(at(0), 1, { kind: 'halve' });
  expect(said(others, at(0))).toEqual([`F: ${tr('insteadOf', { a: tr('length4'), b: tr('length8') })}`, tr('putIn', { a: 'F' })]);
});
test('notes are named as singers say them', () => {
  localStorage.clear();
  expect(['F#4', 'Bb4', 'B4', 'Eb4', 'Ab3', 'C4'].map(spokenPitch)).toEqual(['F♯', 'B♭', 'B', 'E♭', 'A♭', 'C']);
});
test('a sign stands only where it is needed: a barline ends every one before it', () => {
  // As a helper library writes it: a reminder after the barline, another one for the key's own flat, none where one is needed.
  const doc = score([['B4/4 Bb4/4 B4/2', 'Bb4/4 B4/4 Bb4/2(', ')Bb4/1']], -1), marks = (m: number) => [...doc.querySelectorAll('measure')[m].querySelectorAll('note')].map((n) => n.querySelector('accidental')?.textContent ?? '');
  for (const n of doc.querySelectorAll('note')) n.querySelector('type')!.insertAdjacentHTML('afterend', '<accidental>flat</accidental>');
  notate(doc);
  expect([marks(0), marks(1), marks(2)]).toEqual([['natural', 'flat', 'natural'], ['', 'natural', 'flat'], ['']]);
});
test('sixteenths under one beam keep both of their beams from the first to the last', () => {
  const doc = score([['C4/16 C4/16 C4/16 C4/16 C4/8 C4/16 C4/16 C4/2']]), all = [...doc.querySelectorAll('note')], beam = (n: number, kind: string) => `<beam number="${n}">${kind}</beam>`;
  // Broken in two, as the file has it.
  [['begin', 'begin'], ['continue', 'end'], ['continue', 'begin'], ['end', 'end'], ['begin', ''], ['continue', 'begin'], ['end', 'end']].forEach(([one, two], i) => all[i].insertAdjacentHTML('beforeend', beam(1, one) + (two ? beam(2, two) : '')));
  notate(doc);
  expect(all.slice(0, 7).map((n) => n.querySelector('beam[number="2"]')?.textContent ?? '')).toEqual(['begin', 'continue', 'continue', 'end', '', 'begin', 'end']);
});
test('a sign is taken away again, and what came after it in the measure follows', () => {
  const edits = new ScanEdits(score([['F#4/4 F#4/4 G4/2', 'F4/1']])), w = at(0);
  expect([edits.hasSign(w, 0, 0), edits.hasSign(w, 1, 0), edits.hasSign(w, 2, 0)]).toEqual([true, false, false]);
  expect(edits.plain(w, 0, 0)).toBe(true);
  expect([now(edits, w), edits.hasSign(w, 0, 0)]).toEqual(['F4/4 F4/4 G4/2', false]);
  edits.undo();
  expect(now(edits, w)).toBe('F#4/4 F#4/4 G4/2');
});
test('several notes move together: by steps they follow the key, by octaves each keeps its sign, a tie stays whole', () => {
  const make = () => score([['C4/4 F#4/4 G4/2(', ')G4/2 A4/2']]), edits = new ScanEdits(make()), spots = [0, 1, 2].map((event) => ({ ...at(0), event }));
  expect(edits.moveAll(spots, 1)).toBe(true);
  expect([now(edits, at(0)), now(edits, at(1))]).toEqual(['D4/4 G4/4 A4/2', 'A4/2 A4/2']);
  expect(heard(written(edits, make), 0, 0)).toBe('D4/1 G4/1 A4/2(');
  edits.undo();
  expect(edits.moveAll(spots, -7)).toBe(true);
  expect([now(edits, at(0)), now(edits, at(1))]).toEqual(['C3/4 F#3/4 G3/2', 'G3/2 A4/2']);
  edits.undo();
  expect(now(edits, at(1))).toBe('G4/2 A4/2'); // one step
  expect([edits.moveAll(spots, 7 * 9), edits.canUndo]).toEqual([false, false]); // there is no such note
});
test('several notes get one length, become rests or go; a measure that is emptied keeps its rests', () => {
  const edits = new ScanEdits(score([['C4/8:la D4/8 E4/4 F4/2', 'G4/1']])), w = at(0), spots = [0, 1].map((event) => ({ ...w, event }));
  edits.setLengths(spots, '16');
  expect([now(edits, w), edits.off(w) !== 0]).toEqual(['C4/16 D4/16 E4/4 F4/2', true]);
  edits.undo();
  edits.removeAll(spots, true);
  expect(now(edits, w)).toBe('r/8 r/8 E4/4 F4/2');
  edits.undo();
  edits.removeAll(spots, false);
  expect(now(edits, w)).toBe('E4/4 F4/2');
  edits.undo();
  edits.removeAll([0, 1, 2, 3].map((event) => ({ ...w, event })), false);
  expect(now(edits, w)).toBe('r/8 r/8 r/4 r/2');
  edits.undo();
  expect(edits.edits.cells).toEqual([]);
});
