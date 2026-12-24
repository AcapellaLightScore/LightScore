import { AudioEngine, unlockAudio } from './audioEngine';
import { createButton, updateButton } from './design-system/dom';
import { scanPlayerRecipe } from './design-system/recipes/shell';
import { tr } from './i18n';
import { icon } from './icons';
import { parsePitch } from './scan-edit';
import type { Score } from './score';

const DEFAULT_BPM = 100, SLOW = 0.6;
const SEMITONES: Record<string, number> = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
const midiOf = (name: string) => { const p = parsePitch(name); return 12 * (p.octave + 1) + SEMITONES[p.step] + p.alter; };
const el = <K extends keyof HTMLElementTagNameMap>(tag: K, cls = '', text = '') => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text) e.textContent = text;
  return e;
};

/** Listening while a scan is checked: one bar below the notes. Who is heard is said where the voices stand. */
export class ScanPlayer {
  readonly root = el('div', scanPlayerRecipe().root);
  private engine: AudioEngine | null = null;
  private score: Score | null = null;
  private starts: number[] = [];
  private slow = false;
  private until = Infinity;
  private frame = 0;
  private topUp = 0;
  private playButton: HTMLButtonElement;
  private place = el('output', scanPlayerRecipe().place);
  private who = el('div', scanPlayerRecipe().who);
  private slowButton: HTMLButtonElement;
  private shown = '';

  /** song: read anew only when something is to be heard. */
  constructor(private song: () => Score, private options: {
    /** Asked before the first sound (a shared rehearsal may be running). */
    mayPlay: () => boolean;
    /** Per part of the song whether it is heard. */
    hears: () => boolean[];
    /** measure: of the song, from 0; beat and length in quarters. */
    onBeat: (measure: number, beat: number, length: number, running: boolean) => void;
    /** The big button. */
    onToggle: () => void;
    /** Everyone, or only the voice one is looking at. */
    onAll: (all: boolean) => void;
  }) {
    const r = scanPlayerRecipe();
    this.root.setAttribute('role', 'group');
    this.root.setAttribute('aria-label', tr('listen'));
    this.playButton = createButton({ text: '', variant: 'player-play', onClick: () => options.onToggle() });
    this.playButton.classList.add('tx-play');
    this.slowButton = createButton({ text: tr('slowly'), variant: 'scan-key', pressed: false, onClick: () => {
      this.slow = !this.slow;
      updateButton(this.slowButton, { pressed: this.slow });
      if (this.engine?.isPlaying()) this.engine.play(this.engine.getCurrentBeat(), this.bpm, 0);
    } });
    this.slowButton.classList.add(...r.slow.split(' '));
    this.root.append(this.playButton, this.place, this.who, this.slowButton);
    this.button(false);
  }

  /** voice: the one one is looking at, null in the overview; some: not everyone is heard. */
  show(who: { voice: string | null; alone: boolean; some: boolean }, place: string) {
    if (!this.isPlaying()) this.place.textContent = who.voice === null ? '' : place;
    const key = JSON.stringify(who);
    if (key === this.shown) return;
    this.shown = key;
    const r = scanPlayerRecipe(), focused = this.who.contains(document.activeElement);
    if (who.voice !== null) {
      const box = el('div', r.choice);
      box.setAttribute('role', 'group');
      box.setAttribute('aria-label', tr('voices'));
      for (const [text, all] of [[tr('onlyVoice', { v: who.voice }), false], [tr('allVoices'), true]] as const) box.append(createButton({ text, variant: 'scan-key', pressed: all !== who.alone, onClick: () => this.options.onAll(all) }));
      this.who.replaceChildren(box);
    } else if (who.some) this.who.replaceChildren(createButton({ text: tr('allOn'), variant: 'scan-key', onClick: () => this.options.onAll(true) }));
    else this.who.replaceChildren(el('p', r.hint, tr('muteHint')));
    if (focused) this.who.querySelector<HTMLElement>('[aria-pressed=true]')?.focus();
  }
  at(place: string) { if (this.place.textContent !== place) this.place.textContent = place; }

  private get bpm() { const t = this.score?.tempo; return (t && t >= 20 && t <= 300 ? t : DEFAULT_BPM) * (this.slow ? SLOW : 1); }
  isPlaying() { return !!this.engine?.isPlaying(); }
  private ready(): AudioEngine {
    if (this.engine) return this.engine;
    this.score = this.song();
    this.starts = this.score.measures.map((m) => m.startBeat);
    this.engine = new AudioEngine(this.score, 'piano');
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
        if (over) this.engine.setPausedBeat(0);
        return;
      }
      this.report(beat, true);
      this.frame = requestAnimationFrame(step);
    };
    this.frame = requestAnimationFrame(step);
  }
  pause() {
    if (!this.isPlaying()) return;
    this.engine!.pause();
    clearInterval(this.topUp);
    cancelAnimationFrame(this.frame);
    this.button(false);
    this.report(this.engine!.getCurrentBeat(), false);
  }
  private report(beat: number, running: boolean) {
    const i = Math.max(0, this.starts.findLastIndex((s) => s <= beat + 1e-6));
    this.options.onBeat(i, Math.max(0, beat - this.starts[i]), (this.starts[i + 1] ?? this.score!.totalBeats) - this.starts[i], running);
  }
  private button(playing: boolean) {
    const label = tr(playing ? 'pause' : 'play');
    this.playButton.replaceChildren(document.createRange().createContextualFragment(icon(playing ? 'pause' : 'play')));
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
