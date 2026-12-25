// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { createButton } from '../src/design-system/dom';
import { tr } from '../src/i18n';
import type { Edits, Reading } from '../src/scan-edit';
import { ScanCompare, shortName, type Comparison, type Stop } from '../src/scanCompare';
import type { Score } from '../src/score';

const audio = vi.hoisted(() => ({ made: 0, muted: [] as string[], tones: [] as number[], playing: false, metronome: false, at: 0, from: 0, bpm: 0 }));
vi.mock('../src/audioEngine', () => ({
  unlockAudio: () => {},
  AudioEngine: class {
    constructor() { audio.made++; audio.muted = []; }
    setPartMixState(id: string, state: string) { audio.muted = audio.muted.filter((x) => x !== id); if (state === 'muted') audio.muted.push(id); }
    previewNote(midi: number) { audio.tones.push(midi); }
    isPlaying() { return audio.playing; }
    setMetronomeEnabled(on: boolean) { audio.metronome = on; }
    play(from: number, bpm: number) { audio.playing = true; audio.from = audio.at = from; audio.bpm = bpm; }
    pause() { audio.playing = false; }
    getCurrentBeat() { return audio.at; }
    getPausedBeat() { return audio.at; }
    setPausedBeat(at: number) { audio.at = at; }
    visualBeat() { return audio.at; }
    tick() {}
    dispose() {}
  },
}));

vi.mock('../src/palette', () => ({ colorForPart: () => 'red' }));

const note = (step: string, type: string, long: number, word = '') => `<note><pitch><step>${step}</step><octave>4</octave></pitch><duration>${long}</duration><voice>1</voice><type>${type}</type>${word ? `<lyric number="1"><syllabic>single</syllabic><text>${word}</text></lyric>` : ''}</note>`;
const head = '<attributes><divisions>2</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>';
const part = (id: string, first: string, second: string) => `<part id="${id}"><measure number="1">${head}${first}</measure><measure number="2">${second}</measure></part>`;
const half = (a: string, b: string, words = ['', '']) => note(a, 'half', 4, words[0]) + note(b, 'half', 4, words[1]);
const printed = `<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Soprano 1</part-name></score-part><score-part id="P2"><part-name>Bass</part-name></score-part></part-list>${part('P1', half('C', 'D', ['la', 'lu']), half('E', 'E'))}${part('P2', half('F', 'F'), half('G', 'G'))}</score-partwise>`;
const staff = [[0, 0, 10, 0], [1, 0, 10, 0], [2, 0, 10, 0], [3, 0, 10, 0], [4, 0, 10, 0], [5, 0, 10, 0], [6, 0, 10, 0], [7, 0, 10, 0], [8, 0, 10, 0]];
const comparison = (): Comparison => ({
  printed, divided: null, lines: [{ part: 0, extra: false }, { part: 1, extra: false }],
  systems: [{ page: 1, numbers: ['1', '2'], widths: [30, 30], staves: [staff, staff], of: [0, 1], notes: [[[[0, 0.3], [2, 0.7]], [[0, 0.2], [2, 0.6]]], [[[0, 0.3], [2, 0.7]], [[0, 0.2], [2, 0.6]]]] }],
} as unknown as Comparison);
const stops: Stop[] = [{ measure: 0, parts: [0], why: ['Ton unsicher'], codes: ['uncertainNotes'] }, { measure: 1, parts: [1], why: ['Bogen unsicher'], codes: ['unmatched_slur'] }];

let view: ScanCompare, kept: Edits[], take: HTMLButtonElement, taken: number;
const side = () => view.root.querySelector<HTMLElement>('.tx-side')!;
/** What is read out: a change or a measure that does not add up, else the heading. */
const says = () => (side().querySelector('[data-say]') ?? side().querySelector('h2'))!.textContent;
const press = (name: string, where: HTMLElement = view.root) => {
  const b = [...where.querySelectorAll('button')].find((x) => (x.getAttribute('aria-label') ?? x.textContent) === name);
  if (!b) throw Error(`no button "${name}" among ${[...where.querySelectorAll('button')].map((x) => x.getAttribute('aria-label') ?? x.textContent).join(' | ')}`);
  b.click();
};
const has = (name: string) => [...side().querySelectorAll('button')].some((x) => (x.getAttribute('aria-label') ?? x.textContent) === name);
const key = (k: string, more: KeyboardEventInit = {}) => view.stage.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...more }));
const show = async (places = stops, readings: Reading[] = []) => {
  kept = []; taken = 0;
  take = createButton({ text: tr('import'), onClick: () => { taken++; } });
  view = new ScanCompare({ ...comparison(), readings }, places, {
    load: () => new Promise(() => {}), song: () => ({ parts: [{ id: 'a' }, { id: 'b' }], measures: [{ startBeat: 0 }, { startBeat: 4 }], totalBeats: 8 } as unknown as Score),
    sung: [0, 1], parts: [0, 1], mayPlay: () => true, onEdit: (e) => kept.push(structuredClone(e)), take, told: document.createElement('div'),
  });
  document.body.replaceChildren(view.root);
  await view.open();
};
beforeEach(() => {
  audio.tones.length = 0; audio.playing = false; audio.metronome = false; audio.at = 0;
  document.documentElement.style.setProperty('--tw-breakpoint-panel', '900px');
  const Watcher = class { observe() {} disconnect() {} unobserve() {} };
  vi.stubGlobal('ResizeObserver', Watcher); vi.stubGlobal('IntersectionObserver', Watcher);
  vi.stubGlobal('CSS', { escape: (s: string) => s });
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  Element.prototype.scrollTo = function () {} as never;
  return show();
});
afterEach(() => { view.dispose(); vi.unstubAllGlobals(); });

test('one always sees how much is left, goes from place to place, and at the end the song is the one thing to press', () => {
  expect(says()).toBe(tr('left', { n: 2 }));
  expect(side().textContent).toContain(tr('seenOf', { n: 0, m: 2 }));
  expect(take.isConnected).toBe(true); // nobody has to look first
  press(tr('firstPlace'));
  expect([view.stage.dataset.view, says()]).toEqual(['band', tr('askNotes')]);
  press(tr('yesRight'));
  expect(says()).toBe(tr('askBows'));
  expect(side().querySelectorAll('.tx-progress [data-seen]')).toHaveLength(1);
  press(tr('yesRight'));
  expect([view.stage.dataset.view, says()]).toEqual(['beside', tr('allSeen')]);
  expect(kept.at(-1)!.settled).toEqual([0, 1]);
  expect(view.stage.querySelectorAll('.tx-doubt[data-settled]').length).toBeGreaterThan(0);
  take.click();
  expect(taken).toBe(1);
});
test('a measure is opened by pressing it on either side; the way back is one button', () => {
  view.stage.querySelectorAll('.tx-notes')[1].querySelector<SVGElement>('.tx-cell[data-measure="0"]')!.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  expect([view.look.band, view.look.line, view.look.measure, view.look.stop]).toEqual([true, 1, 0, -1]);
  expect(says()).toBe(tr('whatWrong'));
  press(tr('backToOverview'), view.root.querySelector<HTMLElement>('.tx-head')!);
  expect(view.look.band).toBe(false);
});
test('whatever is changed is said and asks for a yes; taking it back leaves nothing', () => {
  view.enter(1, 0);
  key('Enter');
  expect(says()).toMatch(/^F, /);
  key('ArrowUp');
  expect(says()).toBe(tr('pitchNow', { a: 'F', b: 'G' }));
  key('ArrowUp');
  expect(side().textContent).toContain(tr('pitchNow', { a: 'F', b: 'A' })); // one change, not two
  expect(side().textContent).not.toContain(tr('moreChanges', { n: 1 }));
  expect(audio.tones).toEqual([65, 67, 69]);
  press(tr('acceptIt'));
  expect(says()).toBe(tr('accepted'));
  expect(kept.at(-1)!.cells).toHaveLength(1);
  key('z', { metaKey: true });
  expect(kept.at(-1)!.cells).toEqual([]);
  // There and back again is no change.
  key('Enter'); key('ArrowUp'); key('ArrowDown');
  expect(has(tr('acceptIt'))).toBe(false);
});
test('back at a measure one dealt with, it says what was read there and what was made of it', () => {
  view.enter(0, 1);
  expect(side().querySelector('.tx-was')).toBeNull();
  key('Enter'); key('ArrowUp');
  press(tr('acceptIt'));
  view.leave();
  expect(side().textContent).toContain(tr('insteadOf', { a: 'E', b: 'F' })); // also in the list of what was changed
  view.enter(0, 1);
  const was = () => side().querySelector('.tx-was');
  expect(was()!.querySelector('li')!.textContent).toBe(tr('insteadOf', { a: 'E', b: 'F' }));
  expect(says()).toBe(tr('stillWrong'));
  view.enter(1, 1);
  expect(was()).toBeNull(); // another voice
  // Looked at and found right: why it was a question.
  view.go(0);
  press(tr('yesRight'));
  view.enter(0, 0);
  expect(side().textContent).toContain(tr('leftAsRead', { w: 'Ton unsicher' }));
});
test('one below the other, a sheet says which page it is from, but only where there are several', async () => {
  const from = () => [...view.stage.querySelectorAll('.tx-system h3 span')].map((n) => n.textContent);
  expect(from()).toEqual([]);
  const two = comparison(), [first] = two.systems;
  two.systems = [{ ...first, numbers: ['1'], widths: [30], notes: first.notes.map((l) => [l[0]]) }, { ...first, page: 2, numbers: ['2'], widths: [30], notes: first.notes.map((l) => [l[1]]) }] as typeof two.systems;
  const other = new ScanCompare(two, [], { ...view.options });
  document.body.replaceChildren(other.root);
  await other.open();
  expect([...other.stage.querySelectorAll('.tx-system h3 span')].map((n) => n.textContent)).toEqual([tr('page', { n: 1 }), tr('page', { n: 2 })]);
  other.dispose();
});
test('a note that is missing is put in, and a measure that does not add up can not be accepted', () => {
  view.go(0);
  key('Enter');
  press(tr('length4'));
  expect(says()).toBe(`${tr('measure', { n: '1' })}: ${tr('missingLength', { x: `1 ${tr('length4')}` })}`);
  expect(has(tr('acceptIt'))).toBe(false);
  key('Enter');
  expect(view.isOpen(0)).toBe(true);
  press(tr('mend_note'));
  expect([says(), view.look.picked!.event]).toEqual([tr('noteAdded'), 1]); // the new one is picked, to be put right
  press(tr('acceptIt'));
  expect([view.isOpen(0), view.look.stop]).toEqual([false, 1]); // settled with it, on to the next
  expect(kept.at(-1)!.cells[0].notes).toHaveLength(3);
});
test('a bow is drawn from note to note, moved and removed', () => {
  view.enter(1, 0);
  press(tr('addBow'));
  expect(says()).toBe(tr('whereBegins'));
  const w = { measure: 0, part: 1, staff: '1', voice: '1' };
  view.aim({ ...w, event: 0 });
  expect(says()).toBe(tr('whereEnds'));
  view.aim({ ...w, event: 1 });
  expect(says()).toBe(tr('tieAdded')); // both are an F
  expect(has(tr('acceptIt'))).toBe(true);
  press(tr('moveEnd'));
  view.aim({ ...w, measure: 1, event: 0 });
  expect(says()).toBe(tr('bowMoved'));
  expect(view.look.bow!.tie).toBe(false);
  expect(view.stage.querySelectorAll('.tx-bow')).toHaveLength(1);
  press(tr('removeBow'));
  expect([says(), view.edits.bows(1)]).toEqual([tr('slurGone'), []]);
});
test('syllables are written in the notes: a hyphen, a space and an underscore each go on to the next note', () => {
  view.enter(0, 0);
  const type = (text: string) => { for (const c of text) { const f = document.activeElement as HTMLInputElement; if (f.dispatchEvent(new InputEvent('beforeinput', { data: c, bubbles: true, cancelable: true }))) f.value = f.selectionStart === 0 && f.selectionEnd === f.value.length ? c : f.value + c; } };
  const words = (measure: number) => view.edits.show({ measure, part: 0, staff: '1', voice: '1' }).map((n) => n.words.get('1') ?? '');
  view.typeAt({ measure: 0, part: 0, staff: '1', voice: '1', event: 0 }, '1');
  type('A-');
  expect((document.activeElement as HTMLInputElement).value).toBe('lu');
  type('men_');
  expect([words(0), view.look.picked!.measure]).toEqual([['A-', 'men_'], 1]);
  type('_'); // held over this one as well
  type('so ');
  expect(words(1)).toEqual(['', 'so']);
  expect(view.stage.querySelectorAll('.tx-tape input')).toHaveLength(0);
  expect(has(tr('acceptIt'))).toBe(true);
});
test('a press on a name gives this voice alone, another one changes over, the same again brings everyone back', () => {
  const bass = () => view.stage.querySelector<HTMLButtonElement>('[data-voice="1"]')!;
  press(tr('onlyVoice', { v: 'Bass' }), view.stage);
  expect([bass().getAttribute('aria-pressed'), bass().hasAttribute('data-mute')]).toEqual(['true', false]);
  press(tr('play'));
  expect(audio.muted).toEqual(['a']);
  press(tr('onlyVoice', { v: 'Soprano 1' }), view.stage);
  expect([audio.muted, bass().hasAttribute('data-mute')]).toEqual([['b'], true]);
  press(tr('onlyVoice', { v: 'Soprano 1' }), view.stage);
  expect(audio.muted).toEqual([]);
  press(tr('onlyVoice', { v: 'Bass' }), view.stage);
  press(tr('allVoices'), view.player.root);
  expect(audio.muted).toEqual([]);
  // In the band one hears the voice one looks at.
  view.enter(1, 0);
  press(tr('play'));
  expect(audio.muted).toEqual(['a']);
  press(tr('allVoices'));
  expect(audio.muted).toEqual([]);
});
test('pausing keeps the place, the timeline goes to a measure, metronome and tempo hold for what follows', () => {
  const line = view.root.querySelector<HTMLInputElement>('#tx-timeline')!, tempo = view.root.querySelector<HTMLInputElement>('#tx-tempo')!, place = () => view.player.root.querySelector('output')!.textContent;
  const drag = (f: HTMLInputElement, to: string) => { f.value = to; f.dispatchEvent(new Event('input')); f.dispatchEvent(new Event('change')); };
  // The app's sliders for the other voices' loudness all move together by this class: these two are none of them.
  expect(view.root.querySelectorAll('.duck-range')).toHaveLength(0);
  press(tr('metronome'));
  drag(tempo, '60');
  drag(line, '1.7');
  expect([place(), audio.at, line.value]).toEqual([tr('measure', { n: '2' }), 4, '1']);
  expect(view.stage.querySelectorAll('.tx-now[data-on]').length).toBeGreaterThan(0); // where it would begin
  press(tr('play'));
  expect([audio.from, audio.bpm, audio.metronome]).toEqual([4, 60, true]);
  audio.at = 6;
  press(tr('pause'));
  expect([audio.at, place(), view.stage.querySelectorAll('.tx-now[data-on]').length > 0]).toEqual([6, tr('measure', { n: '2' }), true]);
  press(tr('play'));
  expect(audio.from).toBe(6);
  press(tr('pause'));
  // In the band it begins at the measure one looks at, and goes on where one paused.
  view.enter(1, 0);
  press(tr('play'));
  expect(audio.from).toBe(0);
  audio.at = 2;
  press(tr('pause'));
  press(tr('play'));
  expect(audio.from).toBe(2);
});
test('a copy of the app that can not open the original says so once, and that nothing is lost', async () => {
  const pages = view as unknown as { page: (n: number) => Promise<unknown> }, said = vi.spyOn(console, 'error').mockImplementation(() => {});
  vi.stubGlobal('createImageBitmap', () => Promise.reject(Error('no picture here')));
  view.options.load = () => Promise.reject(Object.assign(Error('no'), { code: 'sandbox_unavailable' }));
  await Promise.all([pages.page(1), pages.page(2)]);
  await pages.page(3);
  expect([...view.stage.querySelectorAll('[role=alert]')].map((n) => n.textContent)).toEqual([tr('pagesAway')]);
  said.mockRestore();
});
test('where a second reading exists, the first and the second are put side by side to choose from', async () => {
  view.dispose();
  await show(stops, [{ measure: 0, part: 0, notes: [['2', 'C4'], ['2', 'E4']] }]);
  press(tr('firstPlace'));
  expect(says()).toBe(tr('askReading'));
  press(tr('secondReading'));
  const pitches = () => view.edits.show({ measure: 0, part: 0, staff: '1', voice: '1' }).map((n) => n.pitches[0]);
  expect([pitches(), says()]).toEqual([['C4', 'E4'], tr('readingTaken')]);
  press(tr('acceptIt'));
  expect([view.isOpen(0), kept.at(-1)!.cells.length]).toEqual([false, 1]);
});
test('names are short beside a line on a phone', () => {
  expect(['Soprano 1', 'Bass', 'Vocal Percussion', 'Alto 2', ''].map(shortName)).toEqual(['S1', 'Ba', 'VP', 'A2', '–']);
});
test('one goes back to a place already looked at and forward again; the card always says which place it is', () => {
  const stand = () => side().textContent;
  press(tr('firstPlace'));
  expect(stand()).toContain(tr('stopOf', { n: 1, m: 2 }));
  expect(side().querySelector<HTMLButtonElement>('[data-do=before]')!.disabled).toBe(true);
  press(tr('yesRight'));
  expect(stand()).toContain(tr('stopOf', { n: 2, m: 2 }));
  press(tr('placeBefore'));
  expect([says(), stand()!.includes(tr('stopOf', { n: 1, m: 2 }))]).toEqual([tr('seenAlready'), true]);
  expect(side().querySelectorAll('.tx-progress [data-here][data-seen]')).toHaveLength(1);
  press(tr('nextOpen'));
  expect([says(), view.look.stop]).toEqual([tr('askBows'), 1]);
  // Opened from the overview, a place that was looked at is still that place.
  view.enter(0, 0);
  expect(view.look.stop).toBe(0);
  // Beside the places the arrows lead to the nearest one on either side.
  view.enter(1, 0);
  expect([view.look.stop, view.stopBeside(-1), view.stopBeside(1)]).toEqual([-1, undefined, 1]);
});
test('with a note in hand there is one way out, always at the foot', () => {
  view.go(0);
  key('Enter');
  expect(has(tr('placeBefore'))).toBe(false); // only one row of arrows at a time
  press(tr('done'));
  expect([view.look.picked, view.look.stop, has(tr('yesRight'))]).toEqual([null, 0, true]);
  key('Enter');
  press(tr('length32'));
  expect(view.note!.length).toBe('32');
  expect([has(tr('done')), has(tr('undo'))]).toEqual([false, true]); // it does not add up
});
test('a sign that is pressed once more is taken away', () => {
  view.enter(1, 0);
  key('Enter');
  const sharp = () => side().querySelector<HTMLButtonElement>('[data-do=sharp]')!, natural = () => side().querySelector<HTMLButtonElement>('[data-do=natural]')!;
  expect([sharp().getAttribute('aria-pressed'), natural().getAttribute('aria-pressed'), natural().disabled]).toEqual(['false', 'false', true]); // sounds like that by the key
  sharp().click();
  expect([view.note!.pitches, sharp().getAttribute('aria-pressed')]).toEqual([['F#4'], 'true']);
  sharp().click();
  expect([view.note!.pitches, has(tr('acceptIt'))]).toEqual([['F4'], false]);
  key('-');
  expect(view.note!.pitches).toEqual(['Fb4']);
  key('-');
  expect(view.note!.pitches).toEqual(['F4']);
});
test('several notes are picked and changed together, as one change', () => {
  const line = (measure: number) => view.edits.show({ measure, part: 0, staff: '1', voice: '1' }).map((n) => (n.rest ? 'r' : n.pitches[0]) + '/' + n.length);
  view.enter(0, 0);
  key('Enter');
  key('ArrowRight', { shiftKey: true });
  key('ArrowRight', { shiftKey: true });
  expect([says(), view.look.group.length]).toEqual([tr('notesPicked', { n: 3 }), 3]);
  key('ArrowLeft', { shiftKey: true });
  expect(view.look.group).toHaveLength(2);
  key('ArrowUp'); key('ArrowUp');
  expect([says(), line(0), line(1)[0]]).toEqual([tr('groupUp', { n: 2, x: tr('steps', { n: 2 }) }), ['E4/2', 'F4/2'], 'E4/2']);
  expect(view.fresh).toHaveLength(1);
  key('ArrowDown'); key('ArrowDown');
  expect([line(0), view.fresh, view.edits.canUndo]).toEqual([['C4/2', 'D4/2'], [], false]);
  press(tr('octaveUp'));
  expect([says(), line(0)]).toEqual([tr('groupUp', { n: 2, x: tr('octaveOne', { n: 1 }) }), ['C5/2', 'D5/2']]);
  key('z', { metaKey: true });
  // By touch: the other end is asked for.
  key('Escape'); key('Enter');
  press(tr('manyNotes'));
  expect(says()).toBe(tr('otherEnd'));
  press(tr('wholeMeasure'));
  expect(view.look.group).toHaveLength(2);
  press(tr('toRests'));
  expect(line(0)).toEqual(['r/2', 'r/2']);
  press(tr('undo'));
  expect(line(0)).toEqual(['C4/2', 'D4/2']);
  press(tr('bowOver'));
  expect(view.edits.bows(0).map((b) => [b.from.event, b.to?.event])).toEqual([[0, 1]]);
});
