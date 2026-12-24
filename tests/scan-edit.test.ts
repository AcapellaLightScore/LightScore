// @vitest-environment jsdom
import { expect, test, vi } from 'vitest';
import { applyEdits, eventsByNote, ScanEdits, type Where } from '../src/scan-edit';
import { changesOf, EditsSaver, portions } from '../src/scanSave';
import { spokenPitch } from '../src/scanFix';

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
test('a measure keeps its length: the next note gives or takes, a rest fills what is left', () => {
  const edits = new ScanEdits(score([['C4/4 D4/4 E4/2']])), w = at(0);
  edits.setLength(w, 0, '4.');
  expect(now(edits, w)).toBe('C4/4. D4/8 E4/2');
  edits.setLength(w, 0, '2');
  expect(now(edits, w)).toBe('C4/2 E4/2');
  expect(edits.fits(w, 1, '1')).toBe(false);
  edits.setLength(w, 1, '4');
  expect(now(edits, w)).toBe('C4/2 E4/4 r/4');
  edits.split(w, 0);
  edits.toggleRest(w, 1);
  expect(now(edits, w)).toBe('C4/4 r/4 E4/4 r/4');
  edits.remove(w, 1, 0);
  expect(now(edits, w)).toBe('C4/2 E4/4 r/4');
  for (let i = 0; i < 6; i++) edits.undo();
  expect(now(edits, w)).toBe('C4/4 D4/4 E4/2');
  expect(edits.edits).toEqual({ cells: [], settled: [] });
  expect(edits.canUndo).toBe(false);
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
test('notes are named as singers say them', () => {
  localStorage.clear();
  expect(['F#4', 'Bb4', 'B4', 'Eb4', 'Ab3', 'C4'].map(spokenPitch)).toEqual(['F♯', 'B♭', 'B', 'E♭', 'A♭', 'C']);
});
