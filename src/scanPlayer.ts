import { AudioEngine, unlockAudio } from './audioEngine';
import { createButton, createInput, updateButton } from './design-system/dom';
import { scanPlayerRecipe } from './design-system/recipes/shell';
import { tr } from './i18n';
import { icon } from './icons';
import { parsePitch } from './scan-edit';
import type { Score } from './score';

const DEFAULT_BPM = 100, TEMPO = { min: 40, max: 120, step: 5 };
const SEMITONES: Record<string, number> = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
const midiOf = (name: string) => { const p = parsePitch(name); return 12 * (p.octave + 1) + SEMITONES[p.step] + p.alter; };
const el = <K extends keyof HTMLElementTagNameMap>(tag: K, cls = '', text = '') => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text) e.textContent = text;
  return e;
};

const picture = (name: Parameters<typeof icon>[0]) => document.createRange().createContextualFragment(icon(name));

/** Listening while a scan is checked: one bar below the notes, in which nothing moves its place. Who is heard is chosen where the voices stand. */
export class ScanPlayer {
  readonly root = el('div', scanPlayerRecipe().root);
  private engine: AudioEngine | null = null;
  private score: Score | null = null;
  private starts: number[] = [];
  /** Percent of the written tempo. */
  private tempo = 100;
  private counting = false;
  private until = Infinity;
  private frame = 0;
  private topUp = 0;
  /** Someone holds the disc of the timeline. */
  private held = false;
  private playButton: HTMLButtonElement;
  private place = el('output', scanPlayerRecipe().place);
  private who = el('div', scanPlayerRecipe().who);
  private line: HTMLInputElement;
  private shown = '';

  /** song: read anew only when something is to be heard. */
  constructor(private song: () => Score, private options: {
    /** How many measures the song has as it is sung. */
    measures: number;
    /** What a measure of the song (from 0) is called. */
    called: (measure: number) => string;
    /** Asked before the first sound (a shared rehearsal may be running). */
    mayPlay: () => boolean;
    /** Per part of the song whether it is heard. */
    hears: () => boolean[];
    /** measure: of the song, from 0; beat and length in quarters. rests: it stopped here and goes on from here. */
    onBeat: (measure: number, beat: number, length: number, state: 'runs' | 'rests' | 'over') => void;
    /** The big button. */
    onToggle: () => void;
    /** Everyone, or only the one voice. */
    onAll: (all: boolean) => void;
  }) {
    const r = scanPlayerRecipe();
    this.root.setAttribute('role', 'group');
    this.root.setAttribute('aria-label', tr('listen'));
    this.playButton = createButton({ text: '', variant: 'player-play', onClick: () => options.onToggle() });
    this.playButton.classList.add('tx-play');

    // Where in the piece: a press or a pull goes to the start of a measure.
    this.line = createInput({ variant: 'player-range', type: 'range', id: 'tx-timeline', attrs: { min: 0, max: Math.max(1, options.measures), step: 'any', 'aria-label': tr('placeInPiece') } });
    this.line.value = '0';
    this.line.addEventListener('input', () => {
      this.held = true;
      if (this.isPlaying()) this.say(this.aimed); else this.seek(this.aimed);
    });
    this.line.addEventListener('change', () => { this.held = false; this.seek(this.aimed); });
    const timeline = el('div', r.timeline);
    timeline.append(this.line);

    const metronome = createButton({ text: '', variant: 'scan-key', pressed: false, attrs: { 'aria-label': tr('metronome'), title: tr('metronome') }, onClick: () => {
      this.counting = !this.counting;
      updateButton(metronome, { pressed: this.counting });
      this.engine?.setMetronomeEnabled(this.counting);
    } });
    metronome.append(picture('metronome'));

    // On a phone the slider unfolds from its value.
    const speed = createInput({ variant: 'player-range', type: 'range', id: 'tx-tempo', attrs: { ...TEMPO } }), label = el('label', r.label, tr('speed')), value = el('output', r.value), slider = el('div', r.slider);
    const unfold = createButton({ text: '', variant: 'scan-key', attrs: { 'aria-expanded': 'false', 'aria-controls': 'tx-tempo-box' }, onClick: () => {
      const open = slider.toggleAttribute('data-open');
      unfold.setAttribute('aria-expanded', String(open));
      if (open) speed.focus();
    } });
    unfold.classList.add(...r.unfold.split(' '));
    slider.id = 'tx-tempo-box';
    label.htmlFor = 'tx-tempo';
    speed.value = '100';
    const say = () => {
      const text = `${this.tempo} %`;
      value.textContent = unfold.textContent = text;
      unfold.setAttribute('aria-label', `${tr('speed')} ${text}`);
      speed.setAttribute('aria-valuetext', text);
    };
    say();
    speed.addEventListener('input', () => {
      this.tempo = Number(speed.value);
      say();
      if (this.engine?.isPlaying()) this.engine.play(this.engine.getCurrentBeat(), this.bpm, 0);
    });
    slider.append(label, speed, value);
    this.root.append(this.playButton, this.place, timeline, this.who, metronome, unfold, slider);
    this.button(false);
  }

  /** voice: the one that can be heard alone (the one looked at, or the one chosen in the overview), null: none is chosen; band: whether one voice is looked at. */
  show(who: { voice: string | null; alone: boolean; band: boolean }, place: string) {
    if (!this.isPlaying()) this.at(place);
    const key = JSON.stringify(who);
    if (key === this.shown) return;
    this.shown = key;
    const r = scanPlayerRecipe(), focused = this.who.contains(document.activeElement);
    this.root.dataset.view = who.band ? 'band' : 'over';
    if (who.voice === null) this.who.replaceChildren();
    else {
      const box = el('div', r.choice);
      box.setAttribute('role', 'group');
      box.setAttribute('aria-label', tr('voices'));
      for (const [text, all] of [[tr('onlyVoice', { v: who.voice }), false], [tr('allVoices'), true]] as const) box.append(createButton({ text, variant: 'scan-key', pressed: all !== who.alone, onClick: () => this.options.onAll(all) }));
      this.who.replaceChildren(box);
    }
    if (focused) (this.who.querySelector<HTMLElement>('[aria-pressed=true]') ?? this.playButton).focus();
  }
  at(place: string) { if (this.place.textContent !== place) this.place.textContent = place; }
  private say(measure: number) {
    const text = this.options.called(measure);
    this.at(text);
    this.line.setAttribute('aria-valuetext', text);
  }
  private get aimed() { return Math.min(this.options.measures - 1, Math.max(0, Math.floor(Number(this.line.value) + 1e-6))); }

  private get bpm() { const t = this.score?.tempo; return (t && t >= 20 && t <= 300 ? t : DEFAULT_BPM) * this.tempo / 100; }
  isPlaying() { return !!this.engine?.isPlaying(); }
  private ready(): AudioEngine {
    if (this.engine) return this.engine;
    this.score = this.song();
    this.starts = this.score.measures.map((m) => m.startBeat);
    this.engine = new AudioEngine(this.score, 'piano');
    this.engine.setMetronomeEnabled(this.counting);
    this.mix();
    return this.engine;
  }
  mix() {
    const hears = this.options.hears();
    this.score?.parts.forEach((p, i) => this.engine?.setPartMixState(p.id, hears[i] ?? true ? 'normal' : 'muted'));
  }
  /** The same music with a correction in it: place and voices stay. */
  refresh() {
    if (!this.engine) return;
    const beat = this.engine.getCurrentBeat(), running = this.engine.isPlaying();
    this.engine.dispose();
    this.engine = null;
    const engine = this.ready();
    if (running) engine.play(beat, this.bpm, 0); else engine.setPausedBeat(beat);
  }
  /** One note, as soon as it is picked or changed. */
  tone(pitch: string) {
    if (this.isPlaying()) return;
    unlockAudio();
    this.ready().previewNote(midiOf(pitch));
  }
  /** To the start of a measure of the song; goes on playing if it was. */
  seek(measure: number) {
    const engine = this.ready(), beat = this.starts[measure] ?? 0;
    this.until = Infinity;
    if (engine.isPlaying()) engine.play(beat, this.bpm, 0); else engine.setPausedBeat(beat);
    this.report(beat, engine.isPlaying() ? 'runs' : 'rests');
  }
  /** from, to: measures of the song from 0 (without `to`); left out: where it stopped, to the end. */
  play(from?: number, to?: number) {
    if (!this.options.mayPlay()) return;
    unlockAudio();
    const engine = this.ready();
    this.until = to === undefined ? Infinity : this.starts[to] ?? Infinity;
    engine.play(from === undefined ? engine.getPausedBeat() : this.starts[from] ?? 0, this.bpm, 0);
    this.button(true);
    // Its own timer: the frames stop in a background tab, the music should not.
    clearInterval(this.topUp);
    this.topUp = window.setInterval(() => { this.engine?.tick(); if (this.engine && this.engine.getCurrentBeat() >= this.until) this.pause(); }, 100);
    cancelAnimationFrame(this.frame);
    const step = (now: number) => {
      if (!this.engine?.isPlaying() || !this.score) return;
      const beat = this.engine.visualBeat(now);
      if (beat >= Math.min(this.until, this.score.totalBeats)) {
        const over = beat >= this.score.totalBeats;
        this.pause();
        if (over) { this.engine.setPausedBeat(0); this.report(0, 'over'); }
        return;
      }
      this.report(beat, 'runs');
      this.frame = requestAnimationFrame(step);
    };
    this.frame = requestAnimationFrame(step);
  }
  /** rests: someone stopped it here and will go on. */
  pause(rests = false) {
    if (!this.isPlaying()) return;
    this.engine!.pause();
    clearInterval(this.topUp);
    cancelAnimationFrame(this.frame);
    this.button(false);
    this.report(this.engine!.getCurrentBeat(), rests ? 'rests' : 'over');
  }
  private report(beat: number, state: 'runs' | 'rests' | 'over') {
    const i = Math.max(0, this.starts.findLastIndex((s) => s <= beat + 1e-6)), into = Math.max(0, beat - this.starts[i]), length = (this.starts[i + 1] ?? this.score!.totalBeats) - this.starts[i];
    if (!this.held) {
      this.line.value = String(i + (length > 0 ? Math.min(1, into / length) : 0));
      this.say(i);
    }
    this.options.onBeat(i, into, length, state);
  }
  private button(playing: boolean) {
    const label = tr(playing ? 'pause' : 'play');
    this.playButton.replaceChildren(picture(playing ? 'pause' : 'play'));
    this.playButton.setAttribute('aria-label', label);
    this.playButton.title = label;
  }
  dispose() {
    clearInterval(this.topUp);
    cancelAnimationFrame(this.frame);
    this.engine?.dispose();
    this.engine = null;
    this.root.remove();
  }
}
