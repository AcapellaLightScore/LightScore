import { createButton, createInput, updateButton, type ButtonOptions } from './design-system/dom';
import { scanFixRecipe } from './design-system/recipes/shell';
import { matchHandheld } from './design-system/theme';
import { lang, tr } from './i18n';
import { icon } from './icons';
import { parsePitch, type Difference, type Mend, type Reading, type Spot, type Where } from './scan-edit';
import type { ScanCompare } from './scanCompare';

/** One head of one note of the printed score. */
export interface Picked extends Spot { head: number }
const SAID = 4; // changes named one by one
type Tab = 'pitch' | 'length' | 'bow' | 'word';

const sign = (name: Parameters<typeof icon>[0]) => document.createRange().createContextualFragment(icon(name));
const el = <K extends keyof HTMLElementTagNameMap>(tag: K, cls = '', text = '') => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text) e.textContent = text;
  return e;
};
const drawing = (svg: string, box = '0 0 24 24') => document.createRange().createContextualFragment(`<svg viewBox="${box}" aria-hidden="true" class="tx-sign">${svg}</svg>`);
const head = (open: boolean) => `<ellipse cx="10" cy="18.5" rx="3.6" ry="2.7" transform="rotate(-20 10 18.5)" fill="${open ? 'none' : 'currentColor'}" stroke="currentColor" stroke-width="1.5"/>`;
const stem = '<path d="M13.4 17.6V4" stroke="currentColor" stroke-width="1.5" fill="none"/>', flag = (y: number) => `<path d="M13.4 ${y}c.6 3.4 5 3.6 3.6 8.4" stroke="currentColor" stroke-width="1.6" fill="none"/>`;
const NOTES: [string, string][] = [
  ['1', '<ellipse cx="12" cy="13" rx="4.8" ry="3.1" fill="none" stroke="currentColor" stroke-width="2"/>'],
  ['2', head(true) + stem], ['4', head(false) + stem], ['8', head(false) + stem + flag(4)], ['16', head(false) + stem + flag(4) + flag(8)], ['32', head(false) + stem + flag(2.6) + flag(6) + flag(9.4)],
];
const LENGTH_KEY: Record<string, string> = { '1': '7', '2': '6', '4': '5', '8': '4', '16': '3', '32': '2' }, SIGN_KEY: Record<string, string> = { flat: '-', natural: '=', sharp: '+' };
const BOW = '<path d="M1 11C7 1 19 1 25 11C19 4 7 4 1 11Z" fill="currentColor"/>';
const SIGNS: [number, string, string][] = [[-1, '♭', 'flat'], [0, '♮', 'natural'], [1, '♯', 'sharp']];

/** As singers say it: "Fis" in German, "F♯" in English. */
export function spokenPitch(name: string): string {
  const { step, alter } = parsePitch(name);
  if (lang !== 'de') return step + ({ 2: '𝄪', 1: '♯', [-1]: '♭', [-2]: '𝄫' }[alter] ?? '');
  if (step === 'B') return ({ 2: 'Hisis', 1: 'His', [-1]: 'B', [-2]: 'Heses' }[alter] ?? 'H');
  const vowel = step === 'A' || step === 'E';
  return alter > 0 ? step + 'is'.repeat(alter) : alter < 0 ? step + (vowel ? 's' : 'es') + 'es'.repeat(-alter - 1) : step;
}
/** "punktierte Viertel"; several: "2 eighths". */
export function lengthName(length: string, n = 1): string {
  const [, base, dot, three] = /^(\d+)(\.?)(t?)$/.exec(length)!, plain = tr('length' + base) + (n > 1 && lang !== 'de' ? 's' : '');
  return dot ? tr('dottedNote', { n: plain }) : three ? `${plain} (${tr('triplet')})` : plain;
}

/** What was read and what stands there now, in a few words: "F♯, was read as F". */
export function changeName(d: Difference): string {
  const name = (pitches: string[]) => (pitches.length ? pitches.map(spokenPitch).join(' + ') : tr('rest'));
  switch (d.kind) {
    case 'pitch': {
      const [a, b] = [name(d.was), name(d.now)];
      if (a !== b) return tr('insteadOf', { a, b });
      // The same name in another octave.
      const high = (pitches: string[]) => pitches.reduce((sum, p) => sum + parsePitch(p).octave, 0);
      return tr(high(d.now) > high(d.was) ? 'higherThanRead' : 'lowerThanRead', { a });
    }
    case 'length': return `${name(d.at)}: ${tr('insteadOf', { a: lengthName(d.was), b: lengthName(d.now) })}`;
    case 'added': return tr('putIn', { a: name(d.at) });
    case 'gone': return tr('noteGone', { a: name(d.at) });
    case 'word': return d.was && d.now ? tr('wordInstead', { a: d.was, b: d.now }) : tr(d.now ? 'wordAdded' : 'wordTaken', { w: d.now || d.was });
    case 'tie': return tr(d.now === 'gone' ? 'tieGone' : 'tieAdded');
    case 'slur': return tr({ added: 'slurAdded', gone: 'slurGone', moved: 'bowMoved' }[d.now]);
  }
}

/**
 * The side of a scan that is being checked: at the top which place one is at and the way to the ones beside it, below it
 * what is asked or what one can do, and at the foot, always in view, the one thing to press when one is through.
 */
export class ScanFix {
  readonly root = el('aside', scanFixRecipe().root);
  private tab: Tab = 'pitch';
  private pictures = new Map<string, SVGSVGElement | null>();
  private heard = '';
  private place = '';
  private told = el('p', scanFixRecipe().spoken);
  private body = el('div', scanFixRecipe().body);
  private foot = el('div', scanFixRecipe().foot);

  constructor(private c: ScanCompare) {
    this.told.setAttribute('role', 'status');
    this.root.setAttribute('aria-label', tr('checking'));
    this.root.append(this.told, this.body, this.foot);
  }

  /* what the panel is made of */
  private title(text: string, more: { kick?: string; about?: string; done?: boolean } = {}) {
    const r = scanFixRecipe(), box = el('div', r.title), h = el('h2', r.heading);
    if (more.kick) box.append(el('p', r.kick, more.kick));
    if (more.done) { h.append(document.createRange().createContextualFragment(icon('check'))); h.classList.add(...r.done.split(' ')); }
    h.append(text);
    box.append(h);
    if (more.about) box.append(el('p', r.text, more.about));
    return box;
  }
  /** name: finds the button again when the panel is built anew, so that the focus stays. */
  private button(name: string, text: string, run: () => void, options: Partial<ButtonOptions> = {}) {
    const b = createButton({ text, variant: options.intent ? 'standard' : 'scan-key', size: 'full-width', ...options, onClick: run });
    b.dataset.do = name;
    return b;
  }
  private first(name: string, text: string, run: () => void, disabled = false) { return this.button(name, text, run, { intent: 'primary', disabled }); }
  private quiet(name: string, text: string, run: () => void, disabled = false) { return this.button(name, text, run, { variant: 'scan-quiet', disabled }); }
  private key(name: string, label: string, content: string | Node, run: () => void, pressed?: boolean, disabled = false, hint = '') {
    const b = createButton({ text: '', variant: 'scan-key', pressed, disabled, onClick: run, attrs: { 'aria-label': label, title: hint ? `${label} (${hint})` : label } });
    b.append(content);
    b.dataset.do = name;
    return b;
  }
  private wide(name: string, text: string, run: () => void, picture?: Node) {
    const b = createButton({ text: '', variant: 'scan-key', onClick: run });
    if (picture) b.append(picture);
    b.append(text);
    b.dataset.do = name;
    return b;
  }
  private row(label: string, content: Element[], cls: string = scanFixRecipe().keys) {
    const box = el('div', cls);
    box.setAttribute('role', 'group');
    box.setAttribute('aria-label', label);
    box.append(...content);
    return box;
  }
  private pair(...content: Element[]) { const box = el('div', scanFixRecipe().pair); box.append(...content); return box; }

  render() {
    const { c } = this, { look } = c, at = document.activeElement as HTMLElement | null, was = at && this.root.contains(at) ? at.dataset.do : undefined;
    const from = was && at instanceof HTMLInputElement ? [at.selectionStart, at.selectionEnd] : null, typed = at instanceof HTMLInputElement ? at.value : '';
    const content = !look.band ? this.overview() : [this.where(), ...(look.draw || look.many ? this.drawing() : [...this.wrong(), ...(look.picked ? (look.group.length ? this.several() : this.tools()) : look.bow ? this.bow() : look.stop >= 0 ? this.stop() : this.free())])];
    const place = [look.band, look.stop, look.measure, !!look.picked].join();
    this.body.replaceChildren(...content);
    if (place !== this.place) { this.place = place; this.body.scrollTop = 0; }
    this.foot.replaceChildren(...(look.band && !look.draw && !look.many ? this.through() : []));
    this.root.dataset.view = look.band ? 'band' : 'over';
    if (was) {
      const again = this.root.querySelector<HTMLElement>(`[data-do="${CSS.escape(was)}"]`) ?? this.root.querySelector<HTMLElement>('[data-ds=button]:not(:disabled)');
      again?.focus({ preventScroll: true });
      if (from && again instanceof HTMLInputElement && again.value === typed) again.setSelectionRange(from[0], from[1]);
    }
    // Said once, for those who hear the page.
    const say = (this.root.querySelector('[data-say]') ?? this.root.querySelector('h2'))?.textContent ?? '';
    if (say !== this.heard) { this.heard = say; this.told.textContent = say; }
  }

  /* ---------------------------------------------------------------- the whole piece */

  private progress() {
    const { c } = this, box = el('div', 'tx-progress ' + scanFixRecipe().progress);
    box.setAttribute('role', 'img');
    box.setAttribute('aria-label', tr('seenOf', { n: c.stops.length - c.openStops.length, m: c.stops.length }));
    c.stops.forEach((_, i) => { const part = el('span'); if (!c.isOpen(i)) part.dataset.seen = ''; if (i === c.look.stop && c.look.band) part.dataset.here = ''; box.append(part); });
    return box;
  }
  private overview(): Element[] {
    const { c } = this, r = scanFixRecipe(), { take, told } = c.options, open = c.openStops.length, total = c.stops.length, wrong = c.wrong[0], out: Element[] = [];
    if (total) out.push(this.progress());
    if (wrong) {
      out.push(this.title(tr('measureOff'), { about: tr('measureOffText', { v: c.nameOf(c.lineOfSpot(wrong)), n: c.number(wrong.measure), x: c.offBy(wrong.off) }) }));
      out.push(this.first('wrong', tr('lookAtMeasure'), () => c.enter(c.lineOfSpot(wrong), wrong.measure)));
    } else if (open) {
      out.push(this.title(tr('left', { n: open }), { kick: tr('seenOf', { n: total - open, m: total }), about: tr('leftText') }));
      out.push(this.first('stops', tr(open < total ? 'nextPlace' : 'firstPlace'), () => c.next(-1)));
    } else out.push(this.title(tr(total ? 'allSeen' : 'looksGood'), { done: true, about: tr(take.hidden ? 'inSong' : total ? 'allSeenText' : 'noSpots') }));
    // The one thing left to do is the one that stands out.
    updateButton(take, open || wrong ? { variant: 'scan-key' } : { variant: 'standard', intent: 'primary', size: 'full-width' });
    out.push(take);
    if (told.childElementCount) out.push(told);
    if (total) out.push(this.list(tr('places'), c.stops.map((s, i) => ({ text: `${tr('measure', { n: c.number(s.measure) })}, ${s.parts?.length ? s.parts.map((p) => c.nameOf(c.notes.lines.findIndex((l) => l.part === p))).join(', ') : tr('allVoices')}`, about: c.isOpen(i) ? this.question(i).short : tr('seen'), seen: !c.isOpen(i), run: () => c.go(i) }))));
    const changes = c.edits.changes;
    if (changes.length) out.push(this.list(tr('changedList'), changes.map((x) => ({ text: `${tr('measure', { n: c.number(x.measure) })}, ${c.nameOf(c.lineOfSpot(x))}`, about: this.namesOf([x]).join(', ') || x.kinds.map((k) => tr('kind_' + k)).join(', '), run: () => c.enter(c.lineOfSpot(x), x.measure) }))));
    out.push(el('p', r.text, tr('tapHint')));
    const choices = this.row(tr('view'), (['beside', 'below'] as const).map((a) => this.button('lay-' + a, tr(a), () => c.lay(a), { variant: 'segment', size: 'standard', pressed: c.arrangement === a })), r.choice), box = el('div', r.views);
    box.append(choices);
    if (c.canDivide) box.append(this.row(tr('ourNotes'), [false, true].map((d) => this.button('set-' + d, tr(d ? 'voicesApart' : 'asPrinted'), () => void c.use(d), { variant: 'segment', size: 'standard', pressed: c.divided === d })), r.choice));
    out.push(box);
    return out;
  }
  private list(label: string, items: { text: string; about: string; seen?: boolean; run: () => void }[]) {
    const r = scanFixRecipe(), box = el('section', r.group), ul = el('ul', r.list);
    for (const [i, item] of items.entries()) {
      const li = el('li'), b = this.button(label + i, '', item.run, { variant: 'review-item', size: 'standard' }), words = el('span', r.entry, item.text);
      if (item.seen !== undefined) { const dot = el('span', 'tx-seen-mark'); dot.toggleAttribute('data-seen', item.seen); if (item.seen) dot.append(document.createRange().createContextualFragment(icon('check'))); b.append(dot); }
      words.append(el('small', r.small, item.about));
      b.append(words);
      li.append(b);
      ul.append(li);
    }
    box.append(el('h3', r.label, label), ul);
    return box;
  }

  /* ---------------------------------------------------------------- one place */

  /** What is asked at a place follows from why it is one. */
  private question(i: number): { ask: string; short: string; bows: boolean } {
    const { codes } = this.c.stops[i], has = (r: RegExp) => codes.some((c) => r.test(c));
    if (has(/tie|slur/)) return { ask: tr('askBows'), short: tr('shortBows'), bows: true };
    if (has(/Rhythm|duration|alignment|meter/)) return { ask: tr('askRhythm'), short: tr('shortRhythm'), bows: false };
    if (has(/Sign/)) return { ask: tr('askSign'), short: tr('shortSign'), bows: false };
    if (has(/Notes/)) return { ask: tr('askNotes'), short: tr('shortNotes'), bows: false };
    if (has(/lyric/)) return { ask: tr('askWords'), short: tr('shortWords'), bows: false };
    return { ask: tr('askMeasure'), short: tr('shortMeasure'), bows: false };
  }
  /** Which place this is, and the way to the one before and after it: also back to one that was looked at already. */
  private where(): Element {
    const { c } = this, r = scanFixRecipe(), box = el('div', r.where), row = el('div', r.name), { stop, measure } = c.look, before = c.stopBeside(-1), after = c.stopBeside(1);
    const to = (name: string, label: string, picture: 'chevronLeft' | 'chevronRight', i: number | undefined) => { const b = this.key(name, tr(label), sign(picture), () => c.go(i!), undefined, i === undefined); return b; };
    const text = el('p', r.stand, stop >= 0 ? tr('stopOf', { n: stop + 1, m: c.stops.length }) : tr('measure', { n: c.number(measure) }));
    if (!c.stops.length) { row.append(text); box.append(row); return box; }
    // With a note or a bow in hand the arrows below go from note to note; two such rows would be mixed up.
    if (c.look.picked || c.look.bow || c.look.draw) { const bar = this.progress(); bar.classList.add(...r.aside.split(' ')); text.classList.add(...r.upright.split(' ')); box.append(text, bar); return box; }
    row.append(to('before', 'placeBefore', 'chevronLeft', before), text, to('later', 'placeAfter', 'chevronRight', after));
    box.append(row, this.progress());
    return box;
  }
  /** A measure that does not add up comes first. */
  private wrong(): Element[] {
    const { c } = this, r = scanFixRecipe(), wrong = c.wrong[0];
    if (!wrong) return [];
    const line = c.lineOfSpot(wrong), here = line === c.look.line, p = c.look.group.findLast((s) => s.measure === wrong.measure) ?? c.look.picked, last = here && p && p.measure === wrong.measure && p.voice === wrong.voice ? p.event : c.edits.show(wrong).length - 1, box = el('div', 'tx-warn ' + r.warn), h = el('h2', r.heading, `${here ? '' : c.nameOf(line) + ', '}${tr('measure', { n: c.number(wrong.measure) })}: ${c.offBy(wrong.off)}`);
    h.dataset.say = '';
    box.append(h);
    if (here) box.append(this.row(tr('measureOff'), c.edits.mends(wrong, last).map((m, i) => this.wide('mend' + i, this.mendName(m), () => c.mend(wrong, last, m)))));
    else box.append(this.wide('wrong', tr('lookAtMeasure'), () => c.enter(line, wrong.measure)));
    return [box];
  }
  /** The foot: what was changed and a yes to it, or the one thing to press when one is through here. */
  private through(): Element[] {
    const { c } = this, r = scanFixRecipe(), { look, fresh } = c, stop = look.stop, undo = () => this.button('back', tr('undo'), () => c.undo(), { disabled: !c.edits.canUndo });
    if (c.wrong.length) return [undo()];
    if (fresh.length) {
      const said = el('p', r.said, fresh[fresh.length - 1]), text = el('div', 'tx-changed ' + r.changed);
      said.dataset.say = '';
      text.append(said);
      if (fresh.length > 1) text.append(el('p', r.small, tr('moreChanges', { n: fresh.length - 1 })));
      return [text, this.pair(this.first('accept', tr('acceptIt'), () => c.accept()), undo())];
    }
    if (look.picked) return [this.first('done', tr('done'), () => c.pick(null))];
    if (look.bow) return [this.first('done', tr('done'), () => c.pickBow(null))];
    if (stop >= 0) {
      const q = this.question(stop), readings = this.readings();
      if (!c.isOpen(stop)) return [c.openStops.length ? this.first('accept', tr('nextOpen'), () => c.accept()) : this.first('leave', tr('backToOverview'), () => c.leave())];
      const yes = this.first('accept', tr(readings.length ? 'thisRight' : 'yesRight'), () => c.accept());
      return [readings.length ? yes : this.pair(yes, this.button('no', tr('noChange'), () => this.wrongHere(q.bows)))];
    }
    return [this.first('leave', tr('backToOverview'), () => c.leave()), ...(c.accepted && c.openStops.length ? [this.button('stops', tr('nextPlace'), () => c.next(-1))] : [])];
  }
  private readings() { const { c } = this, part = c.notes.lines[c.look.line].part; return c.edits.readings(c.readings, c.stops[c.look.stop].measure).filter((x) => x.part === part); }
  private mendName(m: Mend): string {
    if (m.kind === 'longer' || m.kind === 'shorter' || m.kind === 'gone') return tr('mend_' + m.kind, { v: m.pitch ? spokenPitch(m.pitch) : tr('rest') });
    return tr('mend_' + m.kind);
  }
  /** The changes of these voices in words; a long list is cut short. */
  private namesOf(voices: Where[]): string[] {
    const all = voices.flatMap((w) => this.c.edits.differences(w)).map(changeName);
    return all.length > SAID ? [...all.slice(0, SAID - 1), tr('andMore', { n: all.length - SAID + 1 })] : all;
  }
  /** Back at a measure that was dealt with: what was read there and what was made of it. Nobody has to remember that. */
  private history(pictured = true): Element[] {
    const { c } = this, r = scanFixRecipe(), { line, measure } = c.look, { part } = c.notes.lines[line], names = this.namesOf(c.edits.voicesIn(measure, part)), stop = c.stops.find((s, i) => s.measure === measure && (!s.parts || s.parts.includes(part)) && !c.isOpen(i));
    if (!names.length) return stop ? [el('p', r.text, tr('leftAsRead', { w: stop.why.join(' · ') || tr('shortMeasure') }))] : [];
    const box = el('section', 'tx-was ' + r.was), ul = el('ul', r.list);
    ul.append(...names.map((name) => el('li', r.before, name)));
    const said = el('div', r.group);
    said.append(el('h3', r.label, tr('changedHere')), ul);
    box.append(said);
    if (pictured) {
      const read = this.picture([measure, part, 0].join(), line, measure, null);
      if (read) { const figure = el('figure', r.figure); figure.append(el('figcaption', r.label, tr('wasRead')), read); box.append(figure); }
    }
    return [box];
  }
  /** A measure as one reading has it. null while it is being drawn; then the panel is built again. */
  private picture(id: string, line: number, measure: number, reading: Reading | null): Node | null {
    const known = this.pictures.get(id);
    if (known === undefined) {
      this.pictures.set(id, null);
      void this.c.small(line, measure, reading).then((svg) => { if (!svg) return; this.pictures.set(id, svg); this.render(); }).catch((e) => console.error('Reading could not be drawn', e));
    }
    return known?.cloneNode(true) ?? null;
  }
  private get asks() { return !this.c.fresh.length && !this.c.wrong.length; }

  private stop(): Element[] {
    const { c } = this, r = scanFixRecipe(), i = c.look.stop, stop = c.stops[i], q = this.question(i), part = c.notes.lines[c.look.line].part, out: Element[] = [], open = c.isOpen(i), readings = this.readings();
    if (this.asks) {
      out.push(this.title(open ? readings.length ? tr('askReading') : q.ask : tr('seenAlready'), { about: open ? stop.why.join(' · ') : undefined, done: !open }));
      if (stop.parts && stop.parts.length > 1) out.push(this.row(tr('voices'), stop.parts.map((p) => { const line = c.notes.lines.findIndex((l) => l.part === p); return this.button('voice' + p, c.nameOf(line), () => c.go(i, line), { variant: 'scan-key', size: 'standard', pressed: line === c.look.line }); })));
      out.push(...this.history(!readings.length));
    }
    if (readings.length) out.push(this.choices(part, stop.measure, readings));
    out.push(el('p', r.hint, tr(open ? 'orTap' : 'whatWrongText')));
    return out;
  }
  /** "No": right to what is most likely wrong. */
  private wrongHere(bows: boolean) {
    const { c } = this, { measure, line } = c.look, own = bows ? c.edits.bows(c.notes.lines[line].part).find((b) => b.from.measure === measure || b.to?.measure === measure) : undefined;
    if (own) { c.pickBow(own); return; }
    if (bows) { c.startBow(); return; }
    const w = c.voices(line, measure)[0];
    if (w) c.pick({ ...w, event: 0, head: 0 }, true);
  }
  /** The readings as notes, to be compared with the photo. The one that is pressed stands in the measure at once. */
  private choices(part: number, measure: number, readings: Reading[]) {
    const { c } = this, r = scanFixRecipe(), own = !c.edits.drawn.some((x) => x.measure === measure && x.part === part), taken = readings.find((x) => c.edits.reads(x)), line = c.look.line;
    return this.row(tr('askReading'), [null, ...readings].map((reading, i) => {
      const id = [measure, part, i].join(), label = tr(['firstReading', 'secondReading', 'thirdReading'][Math.min(2, i)]), pressed = reading ? taken === reading : own;
      const b = createButton({ text: '', variant: 'scan-choice', pressed, attrs: { 'aria-label': label }, onClick: () => { if (!pressed) c.take(part, reading); } });
      b.dataset.do = 'reading' + i;
      b.append(this.picture(id, line, measure, reading) ?? label);
      return b;
    }), r.readings);
  }
  private free(): Element[] {
    const { c } = this, r = scanFixRecipe();
    if (!this.asks) return [el('p', r.text, tr('orTap'))];
    if (c.accepted) return [this.title(tr('accepted'), { done: true, about: tr('acceptedText') })];
    const before = this.history();
    return [...before, this.title(tr(before.length ? 'stillWrong' : 'whatWrong'), { about: tr('whatWrongText') }), this.wide('draw', tr('addBow'), () => c.startBow(), drawing(BOW, '0 0 26 12'))];
  }

  /* ---------------------------------------------------------------- one note */

  private tools(): Element[] {
    const { c } = this, r = scanFixRecipe(), p = c.look.picked!, note = c.note;
    if (!note) return [];
    const [, base = '', dot = '', three = ''] = /^(\d+)(\.?)(t?)$/.exec(note.length ?? '') ?? [], pitch = note.pitches[p.head], sung = !note.rest && !note.drum && !!pitch, out: Element[] = [];
    const name = el('div', r.name), h = el('h2', r.heading + ' ' + r.center, [note.rest ? tr('rest') : sung ? spokenPitch(pitch) : tr('note'), base ? lengthName(note.length!) : ''].filter(Boolean).join(', '));
    name.append(this.key('previous', tr('previousNote'), sign('chevronLeft'), () => c.walk(-1)), h, this.key('following', tr('nextNote'), sign('chevronRight'), () => c.walk(1)));
    out.push(name);
    const tabs: [Tab, string][] = [...(sung ? [['pitch', 'pitchTab'] as [Tab, string]] : []), ['length', 'length'], ...(note.rest ? [] : [['bow', 'slurName'], ['word', 'syllable']] as [Tab, string][])], tab = tabs.some(([t]) => t === this.tab) ? this.tab : tabs[0][0], phone = matchHandheld().matches;
    if (phone) out.push(this.row(tr('change'), tabs.map(([t, text]) => this.button('tab-' + t, tr(text), () => { this.tab = t; this.render(); }, { variant: 'segment', size: 'standard', pressed: t === tab })), r.choice));
    const part = (t: Tab, label: string, ...content: Element[]) => { if (phone && t !== tab) return; const box = el('div', r.group); if (!phone) box.append(el('h3', r.label, label)); box.append(...content); out.push(box); };
    if (sung) {
      const { alter } = parsePitch(pitch);
      part('pitch', tr('pitchTab'), this.row(tr('pitch'), [this.key('higher', tr('higher'), sign('chevronUp'), () => c.move(1), undefined, false, '↑'), this.key('lower', tr('lower'), sign('chevronDown'), () => c.move(-1), undefined, false, '↓'), ...SIGNS.map(([a, text, label]) => {
        // Pressed is the sign that stands there: once more takes it away. What the key says anyway needs none.
        const on = c.signed && alter === a, b = this.key(label, tr(on ? 'signAway' : label), el('span', r.glyph, text), () => c.sign(a), on, !on && alter === a, SIGN_KEY[label]);
        if (!on && alter === a) b.title = tr('signByKey');
        return b;
      })], r.five));
    }
    part('length', tr('length'), this.lengths(base, !!dot, !!three));
    if (!note.rest) {
      const bows = c.edits.bowsOn(p);
      part('bow', tr('slurName'), this.row(tr('slurName'), [this.wide('bow', tr('bowFrom'), () => c.startBow(p), drawing(BOW, '0 0 26 12')), ...bows.slice(0, 2).map((b, i) => this.wide('bow' + i, tr(bows.length > 1 ? (b.tie ? 'tieChange' : 'slurChange') : 'bowChange'), () => c.pickBow(b)))]));
      part('word', tr('syllable'), ...this.words(p), el('p', r.help, tr('syllableKeys')));
    }
    part('length', tr('insert'), this.row(tr('insert'), [this.wide('add-before', tr('noteBefore'), () => c.addNote(true)), this.wide('add-behind', tr('noteBehind'), () => c.addNote(false))]));
    const rest = el('div', r.quiet);
    rest.append(this.quiet('silent', tr(note.rest ? 'toNote' : 'toRest'), () => c.toggleRest()), this.quiet('gone', tr('takeAway'), () => c.removeNote()), this.quiet('many', tr('manyNotes'), () => c.gather(true)));
    out.push(rest);
    return out;
  }
  /** base: the length that applies; '': none, or not the same for all. */
  private lengths(base: string, dot: boolean, three: boolean) {
    const { c } = this, length = (b: string) => b + (b === base ? '' : three && ['2', '4', '8', '16', '32'].includes(b) ? 't' : '');
    return this.row(tr('length'), [...NOTES.map(([value, picture]) => this.key('length' + value, tr('length' + value), drawing(picture), () => c.setLength(length(value)), value === base, false, LENGTH_KEY[value])),
      this.key('dot', tr('dotted'), drawing(head(false) + stem + '<circle cx="18" cy="18" r="1.7" fill="currentColor"/>'), () => c.dot(), dot, !base || three || base === '64', '.'),
      this.key('three', tr('triplet'), '3', () => c.setLength(base + (three ? '' : 't')), three, !base || dot || base === '1' || base === '64')], scanFixRecipe().lengths);
  }
  /** Several notes: what one does with them, one does with all. */
  private several(): Element[] {
    const { c } = this, r = scanFixRecipe(), all = c.chosen, sung = all.filter((n) => n.pitches.length && !n.drum), same = new Set(all.map((n) => n.length ?? '')), [, base = '', dot = '', three = ''] = (same.size === 1 && /^(\d+)(\.?)(t?)$/.exec([...same][0])) || [], out: Element[] = [];
    const part = (label: string, ...content: Element[]) => { const box = el('div', r.group); box.append(el('h3', r.label, label), ...content); out.push(box); };
    out.push(this.title(tr('notesPicked', { n: all.length })));
    if (sung.length) part(tr('pitchTab'), this.row(tr('pitch'), [this.key('higher', tr('higher'), sign('chevronUp'), () => c.move(1), undefined, false, '↑'), this.key('lower', tr('lower'), sign('chevronDown'), () => c.move(-1), undefined, false, '↓'), this.wide('octaveUp', tr('octaveUp'), () => c.move(7)), this.wide('octaveDown', tr('octaveDown'), () => c.move(-7))], r.shifts));
    part(tr('length'), this.lengths(base, !!dot, !!three));
    if (sung.length > 1) part(tr('slurName'), this.wide('bow', tr('bowOver'), () => c.bowOver(), drawing(BOW, '0 0 26 12')));
    const rest = el('div', r.quiet);
    rest.append(this.quiet('silent', tr('toRests'), () => c.toggleRest(), !sung.length), this.quiet('gone', tr('takeAway'), () => c.removeNote()));
    out.push(rest);
    return out;
  }
  private words(p: Picked): Element[] {
    const { c } = this, r = scanFixRecipe(), verses = c.edits.verses(p), note = c.note!;
    return verses.map((verse) => {
      const input = createInput({ variant: 'transcription', type: 'text', value: note.words.get(verse) ?? '', attrs: { placeholder: tr('noSyllable') } }), label = verses.length > 1 ? tr('verse', { n: verse }) : tr('syllable');
      input.autocomplete = 'off';
      input.spellcheck = false;
      input.maxLength = 80;
      input.dataset.do = 'word' + verse;
      input.setAttribute('autocapitalize', 'off');
      const spot = { ...p };
      input.addEventListener('change', () => c.word(spot, verse, input.value));
      c.syllables(input, { spot: () => spot, verse, held: c.holding, go: (to, held) => {
        if (!to) { input.blur(); return; }
        c.holding = held;
        c.pick({ ...to, head: 0 });
        const next = this.root.querySelector<HTMLInputElement>(`input[data-do="word${CSS.escape(verse)}"]`);
        next?.focus();
        next?.select();
      } });
      if (verses.length < 2) { input.setAttribute('aria-label', label); return input; }
      const box = el('label', 'tx-word ' + r.word, label);
      box.append(input);
      return box;
    });
  }

  /* ---------------------------------------------------------------- a bow */

  private drawing(): Element[] {
    const { c } = this;
    if (c.look.many) return [this.title(tr('otherEnd'), { about: tr('otherEndText') + (matchHandheld().matches ? '' : ' ' + tr('otherEndFrame')) }), this.wide('whole', tr('wholeMeasure'), () => c.wholeMeasure()), this.quiet('cancel', tr('cancel'), () => c.gather(false))];
    const { asks, instead } = c.look.draw!, ends = asks === 'to';
    return [this.title(tr(ends ? 'whereEnds' : 'whereBegins'), { about: tr(ends ? 'tapLast' : 'tapFirst'), kick: instead ? tr('bowChange') : undefined }), ...(c.overEdge ? [this.button('edge', tr('overEdge'), () => c.aim(null))] : []), this.quiet('cancel', tr('cancel'), () => c.stopDrawing())];
  }
  private bow(): Element[] {
    const { c } = this, r = scanFixRecipe(), b = c.look.bow!, say = (s: Spot) => { const n = c.edits.show(s)[s.event]; return n.pitches.length ? spokenPitch(n.pitches[n.pitches.length - 1]) : tr('note'); }, a = say(b.from), out: Element[] = [];
    const about = !b.to ? tr('edgeText', { a }) : b.tie ? tr('tieText', { a }) : tr('slurText', { a, b: say(b.to) });
    if (this.asks) out.push(this.title(tr(b.tie ? 'tieName' : 'slurName'), { about })); else out.push(el('p', r.text, about));
    out.push(this.pair(this.button('start', tr('moveStart'), () => c.startBow(null, b, 'from')), this.button('end', tr('moveEnd'), () => c.startBow(null, b, 'to'))));
    const rest = el('div', r.quiet);
    rest.append(this.quiet('gone', tr('removeBow'), () => c.removeBow()));
    out.push(rest);
    return out;
  }
}
