import { AudioEngine, unlockAudio } from './audioEngine';
import { slideTray } from './design-system/behavior';
import { createButton, createInput, updateButton } from './design-system/dom';
import { scanListenRecipe } from './design-system/recipes/shell';
import { tr } from './i18n';
import { icon } from './icons';
import type { Score } from './score';

const DEFAULT_BPM = 100;
const el = <K extends keyof HTMLElementTagNameMap>(tag: K, cls = '', text = '') => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text) e.textContent = text;
  return e;
};
const iconNode = (name: 'play' | 'pause') => document.createRange().createContextualFragment(icon(name));

/**
 * Listening while checking a scan: a small panel between the engraved score and the original. All voices or only some,
 * slower or faster, from any measure. What sounds is reported frame by frame, so both sides can show it.
 */
export class ScanListen {
  readonly root = el('section', scanListenRecipe().root);
  private engine: AudioEngine;
  private starts: number[];
  private chosen: Set<string>;
  private bpm: number;
  private speed = 1;
  private frame = 0;
  private topUp = 0;
  private playButton: HTMLButtonElement;
  private place = el('p', scanListenRecipe().place);
  private voices: { id: string; button: HTMLButtonElement }[] = [];
  private everyone: HTMLButtonElement;

  constructor(private score: Score, private options: {
    /** beat in quarters; parts: the chosen voices by index, null for all. */
    onBeat: (beat: number, parts: number[] | null, playing: boolean) => void;
    onClose: () => void;
    /** Asked before the first sound (a shared rehearsal may be running). */
    mayPlay: () => boolean;
  }) {
    this.engine = new AudioEngine(score, 'piano');
    this.starts = score.measures.map((m) => m.startBeat);
    this.chosen = new Set(score.parts.map((p) => p.id));
    this.bpm = score.tempo && score.tempo >= 20 && score.tempo <= 300 ? score.tempo : DEFAULT_BPM;
    const recipe = scanListenRecipe();
    this.root.setAttribute('aria-label', tr('listen'));
    this.playButton = createButton({ text: '', variant: 'player-play', onClick: () => this.toggle() });
    this.playButton.classList.add('tx-play');
    this.button(false);
    const head = el('div', recipe.head);
    head.append(this.playButton, this.place);
    this.everyone = createButton({ text: tr('allVoices'), pressed: true, variant: 'transcription-language', onClick: () => this.choose(null) });
    const voices = slideTray(el('div', recipe.voices)); // one chosen: a slide; several: each shows itself
    voices.setAttribute('role', 'group');
    voices.setAttribute('aria-label', tr('voices'));
    voices.append(this.everyone);
    for (const part of score.parts) {
      const button = createButton({ text: part.name, pressed: false, variant: 'transcription-language', onClick: () => this.choose(part.id) });
      this.voices.push({ id: part.id, button });
      voices.append(button);
    }
    const speed = createInput({ variant: 'player-range', type: 'range', id: 'tx-speed', attrs: { min: 40, max: 120, step: 5 } });
    speed.value = '100';
    const label = el('label', recipe.label, tr('speed')), value = el('output', recipe.value);
    label.htmlFor = 'tx-speed';
    const say = () => { value.textContent = `${Math.round(this.speed * 100)} %`; speed.setAttribute('aria-valuetext', value.textContent); };
    say();
    speed.addEventListener('input', () => {
      this.speed = Number(speed.value) / 100;
      say();
      if (this.engine.isPlaying()) this.engine.play(this.engine.getCurrentBeat(), this.bpm * this.speed, 0);
    });
    const tempo = el('div', recipe.speed);
    tempo.append(label, value, speed);
    const close = createButton({ text: tr('close'), intent: 'quiet', size: 'compact', onClick: () => options.onClose() });
    close.classList.add('tx-link');
    this.root.append(head, ...(score.parts.length > 1 ? [voices] : []), tempo, close); // one voice alone: nothing to choose
    this.report();
  }

  get parts(): number[] | null {
    return this.chosen.size === this.score.parts.length ? null : this.score.parts.flatMap((p, i) => (this.chosen.has(p.id) ? [i] : []));
  }
  get measureStarts() { return this.starts; }
  isPlaying() { return this.engine.isPlaying(); }

  /** One voice alone first; more can join it. The last one taken away brings everyone back. */
  private choose(id: string | null) {
    const all = this.score.parts.map((p) => p.id);
    if (id === null) this.chosen = new Set(all);
    else if (this.chosen.size === all.length) this.chosen = new Set([id]);
    else {
      if (this.chosen.has(id)) this.chosen.delete(id);
      else this.chosen.add(id);
      if (!this.chosen.size) this.chosen = new Set(all);
    }
    const every = this.chosen.size === all.length;
    updateButton(this.everyone, { pressed: every });
    for (const { id: part, button } of this.voices) {
      updateButton(button, { pressed: !every && this.chosen.has(part) });
      this.engine.setPartMixState(part, this.chosen.has(part) ? 'normal' : 'muted');
    }
    this.report();
  }

  toggle() {
    if (this.engine.isPlaying()) this.pause();
    else this.play();
  }

  /** The same music with a correction in it: place, voices and speed stay. */
  update(score: Score) {
    const beat = this.engine.getCurrentBeat(), running = this.engine.isPlaying();
    this.engine.dispose();
    this.score = score;
    this.engine = new AudioEngine(score, 'piano');
    this.starts = score.measures.map((m) => m.startBeat);
    for (const { id } of this.voices) this.engine.setPartMixState(id, this.chosen.has(id) ? 'normal' : 'muted');
    if (running) this.engine.play(beat, this.bpm * this.speed, 0);
    else this.engine.setPausedBeat(beat);
  }

  private play() {
    if (!this.options.mayPlay()) return;
    unlockAudio();
    this.engine.play(this.engine.getPausedBeat(), this.bpm * this.speed, 0);
    this.button(true);
    // Its own timer: the frames stop in a background tab, the music should not.
    clearInterval(this.topUp);
    this.topUp = window.setInterval(() => this.engine.tick(), 200);
    cancelAnimationFrame(this.frame);
    const step = (now: number) => {
      if (!this.engine.isPlaying()) return;
      const beat = this.engine.visualBeat(now);
      if (beat >= this.score.totalBeats) {
        this.pause();
        this.engine.setPausedBeat(0);
        this.report();
        return;
      }
      this.report(beat);
      this.frame = requestAnimationFrame(step);
    };
    this.frame = requestAnimationFrame(step);
  }

  pause() {
    if (this.engine.isPlaying()) this.engine.pause();
    clearInterval(this.topUp);
    cancelAnimationFrame(this.frame);
    this.button(false);
    this.report();
  }

  /** To the start of a measure (from 1); goes on playing if it was. */
  seek(measure: number) {
    const beat = this.starts[measure - 1];
    if (beat === undefined) return;
    if (this.engine.isPlaying()) this.engine.play(beat, this.bpm * this.speed, 0);
    else this.engine.setPausedBeat(beat);
    this.report(beat);
  }

  private button(playing: boolean) {
    this.playButton.replaceChildren(iconNode(playing ? 'pause' : 'play'));
    this.playButton.setAttribute('aria-label', tr(playing ? 'pause' : 'play'));
    this.playButton.title = tr(playing ? 'pause' : 'play');
  }

  private report(beat = this.engine.getCurrentBeat()) {
    const i = Math.max(0, this.starts.findLastIndex((s) => s <= beat + 1e-6)), text = tr('measure', { n: i + 1 });
    if (this.place.textContent !== text) this.place.textContent = text;
    this.options.onBeat(Math.max(0, beat), this.parts, this.engine.isPlaying());
  }

  dispose() {
    clearInterval(this.topUp);
    cancelAnimationFrame(this.frame);
    this.engine.dispose();
    this.root.remove();
  }
}
