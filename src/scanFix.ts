import { createButton, createIconButton, createInput, updateButton } from './design-system/dom';
import { scanFixRecipe } from './design-system/recipes/shell';
import { lang, tr } from './i18n';
import { parsePitch, type Reading, type ScanEdits, type Shown, type Where } from './scan-edit';

/** One head of one note of the printed score. */
export interface Picked extends Where { event: number; head: number }

const el = <K extends keyof HTMLElementTagNameMap>(tag: K, cls = '', text = '') => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text) e.textContent = text;
  return e;
};
const drawing = (svg: string) => document.createRange().createContextualFragment(`<svg viewBox="0 0 24 24" aria-hidden="true" class="tx-sign">${svg}</svg>`);
const head = (open: boolean) => `<ellipse cx="10" cy="18.5" rx="3.6" ry="2.7" transform="rotate(-20 10 18.5)" fill="${open ? 'none' : 'currentColor'}" stroke="currentColor" stroke-width="1.5"/>`;
const stem = '<path d="M13.4 17.6V4" stroke="currentColor" stroke-width="1.5" fill="none"/>', flag = (y: number) => `<path d="M13.4 ${y}c.6 3.4 5 3.6 3.6 8.4" stroke="currentColor" stroke-width="1.6" fill="none"/>`;
const NOTES: [string, string][] = [
  ['1', '<ellipse cx="12" cy="13" rx="4.8" ry="3.1" fill="none" stroke="currentColor" stroke-width="2"/>'],
  ['2', head(true) + stem], ['4', head(false) + stem], ['8', head(false) + stem + flag(4)], ['16', head(false) + stem + flag(4) + flag(8)],
];
const SIGNS: [number, string][] = [[-1, '♭'], [0, '♮'], [1, '♯']];

/** As singers say it: "Fis" in German, "F♯" in English. */
export function spokenPitch(name: string): string {
  const { step, alter } = parsePitch(name);
  if (lang !== 'de') return step + ({ 2: '𝄪', 1: '♯', [-1]: '♭', [-2]: '𝄫' }[alter] ?? '');
  if (step === 'B') return ({ 2: 'Hisis', 1: 'His', [-1]: 'B', [-2]: 'Heses' }[alter] ?? 'H');
  const vowel = step === 'A' || step === 'E';
  return alter > 0 ? step + 'is'.repeat(alter) : alter < 0 ? step + (vowel ? 's' : 'es') + 'es'.repeat(-alter - 1) : step;
}

/** Everything that settles or changes one measure. It stands beside the notes; what it changes is drawn elsewhere. */
export class ScanFix {
  /** For the place one is looking at: is it right, or does the other reading fit? */
  readonly settling = el('div', scanFixRecipe().settling);
  /** For the note that was picked. */
  readonly changing = el('div', scanFixRecipe().changing);
  picked: Picked | null = null;
  /** Whether the notes shown are the ones that can be picked. */
  open = true;
  private measure: number | null = null;
  private parts: number[] | null = null;
  private doubted = false;
  private right: HTMLButtonElement;
  private other = el('div', scanFixRecipe().readings);
  private hint = el('p', scanFixRecipe().hint);
  private tools = el('div', scanFixRecipe().tools);
  private name = el('p', scanFixRecipe().name);
  private pitch: HTMLElement;
  private signs = new Map<number, HTMLButtonElement>();
  private lengths = new Map<string, HTMLButtonElement>();
  private dot: HTMLButtonElement;
  private three: HTMLButtonElement;
  private halve: HTMLButtonElement;
  private silent: HTMLButtonElement;
  private gone: HTMLButtonElement;
  private words = el('div', scanFixRecipe().words);
  private back: HTMLButtonElement;
  private fresh: HTMLButtonElement;

  constructor(private edits: ScanEdits, private options: {
    readings: Reading[];
    partName: (part: number) => string;
    /** Something reads differently now. */
    changed: () => void;
    /** Another note is picked, or none. */
    moved: () => void;
    /** The place is settled: on to the next open one. */
    next: () => void;
  }) {
    const r = scanFixRecipe();
    const word = (text: string, run: () => void) => createButton({ text, variant: 'transcription-language', onClick: run });
    const sign = (label: string, content: Node, run: () => void) => {
      const b = createIconButton({ label, icon: content, variant: 'transcription', size: 'compact', onClick: run });
      return b;
    };
    const row = (label: string, ...content: HTMLElement[]) => {
      const box = el('div', content[0]?.dataset.ds === 'icon-button' ? r.signs : r.row);
      box.setAttribute('role', 'group');
      box.setAttribute('aria-label', label);
      box.append(...content);
      return box;
    };
    this.right = createButton({ text: tr('settle'), size: 'compact', pressed: false, onClick: () => {
      if (this.measure === null) return;
      const on = !this.edits.isSettled(this.measure);
      this.edits.settle(this.measure, on);
      this.options.changed();
      if (on) this.options.next();
    } });
    this.settling.append(this.other, this.right);

    this.name.setAttribute('aria-live', 'polite');
    this.pitch = row(tr('pitch'), sign(tr('lower'), document.createTextNode('↓'), () => this.move(-1)), sign(tr('higher'), document.createTextNode('↑'), () => this.move(1)));
    for (const [alter, text] of SIGNS) {
      const b = sign(tr(alter < 0 ? 'flat' : alter ? 'sharp' : 'natural'), document.createTextNode(text), () => this.act((p) => this.keepHead(p, () => this.edits.sign(p, p.event, p.head, alter))));
      this.signs.set(alter, b);
      this.pitch.append(b);
    }
    for (const [value, picture] of NOTES) this.lengths.set(value, sign(tr('length' + value), drawing(picture), () => this.lengthen({ base: value })));
    this.dot = sign(tr('dotted'), drawing(head(false) + stem + '<circle cx="18" cy="18" r="1.7" fill="currentColor"/>'), () => this.lengthen({ dot: true }));
    this.three = sign(tr('triplet'), document.createTextNode('3'), () => this.lengthen({ three: true }));
    const length = row(tr('length'), ...this.lengths.values(), this.dot, this.three);
    this.halve = word(tr('split'), () => this.act((p) => this.edits.split(p, p.event)));
    this.silent = word(tr('toRest'), () => this.act((p) => this.edits.toggleRest(p, p.event)));
    this.gone = word(tr('takeAway'), () => this.act((p) => this.edits.remove(p, p.event, p.head)));
    this.back = word(tr('undo'), () => this.undo());
    this.fresh = word(tr('asRead'), () => { if (this.measure !== null) { this.edits.reset(this.measure); this.after(); } });
    this.tools.append(this.name, this.pitch, length, row(tr('note'), this.halve, this.silent, this.gone), this.words);
    this.changing.append(this.hint, this.tools, row(tr('undo'), this.back, this.fresh));
    this.render();
  }

  /** The measure one is looking at; parts: whose are uncertain, null: all. */
  look(measure: number | null, doubted: boolean, parts: number[] | null) {
    this.measure = measure;
    this.doubted = doubted;
    this.parts = parts;
    if (this.picked && this.picked.measure !== measure) this.picked = null;
    this.render();
  }
  pick(picked: Picked | null) {
    this.picked = picked;
    if (picked) this.measure = picked.measure;
    this.render();
    this.options.moved();
  }
  /** What is picked, as it reads now. */
  get note(): Shown | undefined { return this.picked ? this.edits.show(this.picked)[this.picked.event] : undefined; }

  /** To the note beside, over the barline too. */
  walk(by: number): boolean {
    const p = this.picked;
    if (!p) return false;
    const event = p.event + by, here = this.edits.show(p);
    if (here[event]) { this.pick({ ...p, event, head: Math.min(p.head, Math.max(0, here[event].pitches.length - 1)) }); return true; }
    const next = { ...p, measure: p.measure + by }, there = this.edits.show(next);
    const at = there.length ? next : this.edits.voicesIn(next.measure, p.part)[0], notes = at && this.edits.show(at);
    if (!notes?.length) return false;
    this.pick({ ...at, event: by > 0 ? 0 : notes.length - 1, head: 0 });
    return true;
  }
  /** The first note of the first voice, then of the next, then none. */
  through(measure: number, parts: number) {
    const voices = Array.from({ length: parts }, (_, part) => this.edits.voicesIn(measure, part)).flat(), p = this.picked;
    const at = p ? voices.findIndex((v) => v.part === p.part && v.staff === p.staff && v.voice === p.voice) + 1 : 0;
    this.pick(voices[at] ? { ...voices[at], event: 0, head: 0 } : null);
  }
  /** Keys that change the picked note. True: it was one of them. */
  key(key: string): boolean {
    if (!this.picked) return false;
    if (key === 'ArrowUp' || key === 'ArrowDown') this.move(key === 'ArrowUp' ? 1 : -1);
    else if (key === 'Delete' || key === 'Backspace') this.act((p) => !this.note?.rest && this.edits.toggleRest(p, p.event));
    else if (key === 'Escape') this.pick(null);
    else return false;
    return true;
  }
  undo() {
    if (!this.edits.canUndo) return;
    this.edits.undo();
    this.after();
  }

  private move(by: number) { this.act((p) => this.keepHead(p, () => this.edits.move(p, p.event, p.head, by))); }
  /** In a chord the changed head can come to stand elsewhere. */
  private keepHead(p: Picked, run: () => boolean) {
    const before = this.edits.show(p)[p.event].pitches;
    if (!run()) return false;
    const now = this.edits.show(p)[p.event].pitches, at = now.findIndex((x) => !before.includes(x));
    if (at >= 0) this.picked = { ...p, head: at };
    return true;
  }
  private act(run: (p: Picked) => boolean) { if (this.picked && run(this.picked)) this.after(); }
  private after() {
    const p = this.picked;
    if (p) {
      const notes = this.edits.show(p), event = Math.min(p.event, notes.length - 1);
      this.picked = event < 0 ? null : { ...p, event, head: Math.min(p.head, Math.max(0, notes[event].pitches.length - 1)) };
    }
    this.render();
    this.options.changed();
  }
  /** The length with one thing about it changed. */
  private wanted(change: { base?: string; dot?: boolean; three?: boolean }): string | null {
    const m = /^(\d+)(\.?)(t?)$/.exec(this.note?.length ?? '');
    if (!m) return change.base ?? null;
    const three = change.three ? !m[3] : !!m[3], dot = !three && (change.dot ? !m[2] : !change.base && !!m[2]);
    return (change.base ?? m[1]) + (dot ? '.' : '') + (three && !change.dot ? 't' : '');
  }
  private can(change: Parameters<ScanFix['wanted']>[0]) {
    const length = this.wanted(change);
    try { return !!length && !!this.picked && this.edits.fits(this.picked, this.picked.event, length); } catch { return false; }
  }
  private lengthen(change: Parameters<ScanFix['wanted']>[0]) {
    const length = this.wanted(change);
    this.act((p) => !!length && this.can(change) && this.edits.setLength(p, p.event, length));
  }

  render() {
    const m = this.measure, note = this.note;
    this.settling.hidden = m === null || !this.doubted;
    if (m !== null && this.doubted) {
      updateButton(this.right, { pressed: this.edits.isSettled(m) });
      this.renderReadings(m);
    }
    this.tools.hidden = !note;
    this.hint.hidden = !!note;
    this.hint.textContent = tr(this.open ? 'changeHint' : 'changeElsewhere');
    updateButton(this.back, { disabled: !this.edits.canUndo });
    this.back.hidden = !this.edits.canUndo;
    this.fresh.hidden = m === null || !this.edits.isChanged(m);
    this.fresh.textContent = tr('asRead');
    if (!note || !this.picked) return;
    const [, base = '', dot = '', three = ''] = /^(\d+)(\.?)(t?)$/.exec(note.length ?? '') ?? [], pitch = note.pitches[this.picked.head];
    const long = base ? tr('length' + base) : '';
    this.name.textContent = [note.rest ? tr('rest') : note.drum || !pitch ? tr('note') : spokenPitch(pitch), long && (dot ? tr('dottedNote', { n: long }) : three ? `${long} (${tr('triplet')})` : long)].filter(Boolean).join(', ');
    this.pitch.hidden = note.rest || note.drum;
    if (pitch && !note.drum) for (const [alter, b] of this.signs) updateButton(b, { pressed: parsePitch(pitch).alter === alter });
    for (const [value, b] of this.lengths) updateButton(b, { pressed: value === base, disabled: value !== base && !this.can({ base: value }) });
    updateButton(this.dot, { pressed: !!dot, disabled: !this.can({ dot: true }) });
    updateButton(this.three, { pressed: !!three, disabled: !this.can({ three: true }) });
    this.three.hidden = !three && !this.can({ three: true });
    this.silent.textContent = tr(note.rest ? 'toNote' : 'toRest');
    this.halve.hidden = note.rest;
    this.gone.hidden = note.rest && this.edits.show(this.picked).length < 2;
    this.renderWords(note);
  }
  /** A choice only where another reading exists. The notes change at once, so one can compare them with the picture. */
  private renderReadings(measure: number) {
    const all = this.edits.readings(this.options.readings, measure).filter((x) => !this.parts || this.parts.includes(x.part));
    const parts = [...new Set(all.map((x) => x.part))].sort((a, b) => a - b), r = scanFixRecipe();
    this.other.replaceChildren(...parts.map((part) => {
      const row = el('div', r.row), theirs = all.filter((x) => x.part === part), taken = theirs.find((x) => this.edits.reads(x));
      row.setAttribute('role', 'group');
      const label = this.options.partName(part) + ': ' + tr('readingChoice');
      row.setAttribute('aria-label', label);
      row.append(el('p', r.label, label));
      const choose = (reading: Reading | null) => { this.picked = null; this.edits.take(measure, part, reading); this.after(); this.options.moved(); };
      const own = !this.edits.edits.cells.some((c) => c.measure === measure && c.part === part);
      row.append(createButton({ text: tr('firstReading'), variant: 'transcription-language', pressed: own, onClick: () => { if (!own) choose(null); } }));
      theirs.forEach((reading, i) => row.append(createButton({ text: tr(i ? 'thirdReading' : 'secondReading'), variant: 'transcription-language', pressed: taken === reading, onClick: () => { if (taken !== reading) choose(reading); } })));
      return row;
    }));
  }
  private renderWords(note: Shown) {
    const p = this.picked!, verses = note.rest ? [] : this.edits.verses(p), inputs = [...this.words.querySelectorAll('input')];
    if (inputs.map((i) => i.dataset.verse).join() !== verses.join()) {
      this.words.replaceChildren(...verses.map((verse) => {
        const label = el('label', scanFixRecipe().word, verses.length > 1 ? tr('verse', { n: verse }) : tr('syllable')), input = createInput({ variant: 'transcription', type: 'text' });
        input.dataset.verse = verse;
        input.autocomplete = 'off';
        input.spellcheck = false;
        input.maxLength = 80;
        const keep = () => { const at = this.picked; if (at && this.edits.setWord(at, at.event, verse, input.value)) this.after(); };
        input.addEventListener('change', keep);
        input.addEventListener('keydown', (event) => {
          if (event.key !== 'Enter') return;
          event.preventDefault();
          keep();
          // On to the next note that is sung: a line of text can be typed in one go.
          while (this.walk(1) && this.note?.rest);
          const next = this.words.querySelector<HTMLInputElement>(`input[data-verse="${CSS.escape(verse)}"]`);
          next?.focus();
          next?.select();
        });
        label.append(input);
        return label;
      }));
    }
    for (const input of this.words.querySelectorAll('input')) {
      const value = note.words.get(input.dataset.verse!) ?? '';
      if (input.value !== value && (document.activeElement !== input || input.dataset.of !== this.place())) input.value = value;
      input.dataset.of = this.place();
    }
  }
  private place() { const p = this.picked!; return [p.measure, p.part, p.staff, p.voice, p.event].join(); }
}
