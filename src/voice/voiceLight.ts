/**
 * The voice light (D54): while practising alone, the microphone shows the singer's own pitch on the
 * score in real time -- a small light at the reading line, at the exact pitch sung, drawing a trace
 * that glows on for a moment and then stays as a thin line in the voice's colour; notes sung in tune
 * light up. Only in the practise-alone mode and with headphones: the microphone must hear the voice,
 * not the playback.
 *
 * The pitch is read on the audio thread (voice-worklet.ts) and placed on the score with the same
 * clock the music is laid out on, so the trace lies exactly on the notes: a reading is moved back by
 * the microphone's own delay and by the time the music took to reach the ear (the output latency,
 * and the device's fine adjustment, which the player already knows) -- no calibration needed.
 */
import workletUrl from './voice-worklet.ts?worker&url';
import { VoiceTrace, type TargetNote } from './trace';
import type { PitchReading } from './pitch';

export type VoiceLightHost = {
  /** The player's audio context (the music's clock). */
  context(): AudioContext;
  /** The beat the music was laid out at, at this audio-clock time; null while it stands still. */
  beatAt(time: number): number | null;
  /** The audio-clock time a beat of the current playback is laid out at; null while it stands still. */
  timeAt(beat: number): number | null;
  secPerBeat(): number;
  /** Seconds from the context's clock to the ear (output latency and the device's adjustment). */
  outputDelay(): number;
  /** Something changed that the score should draw. */
  changed(): void;
};

export type VoiceSource = { kind: 'microphone' } | { kind: 'recording'; url: string; secPerBeat: number };

/** Assumed where the browser does not report the microphone's latency. */
const DEFAULT_INPUT_LATENCY = 0.015;

const modules = new WeakMap<AudioContext, Promise<void>>();

export class VoiceLight {
  readonly trace = new VoiceTrace();
  /** The colour of the voice being sung (null: none chosen -- the light is neutral and nothing is judged). */
  color: string | null = null;
  private source: VoiceSource | null = null;
  private node: AudioWorkletNode | null = null;
  private sink: GainNode | null = null;
  private stream: MediaStream | null = null;
  private input: AudioNode | null = null;
  private recording: { buffer: AudioBuffer; player: AudioBufferSourceNode | null; gain: GainNode } | null = null;
  private inputLatency = 0;

  constructor(private host: VoiceLightHost) {}

  get active(): boolean {
    return this.source !== null;
  }

  /** Whether the music is moving (the trace grows only then; standing still, just the light follows). */
  get playing(): boolean {
    return this.host.beatAt(this.host.context().currentTime) !== null;
  }

  get secPerBeat(): number {
    return this.host.secPerBeat();
  }

  /** Starts listening. Rejects if the microphone is refused or not available. */
  async start(source: VoiceSource) {
    if (this.source) this.stop();
    const ctx = this.host.context();
    let loading = modules.get(ctx);
    if (!loading) {
      loading = ctx.audioWorklet.addModule(workletUrl);
      modules.set(ctx, loading);
    }
    await loading;
    const node = new AudioWorkletNode(ctx, 'voice-pitch', { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1], channelCount: 1, channelCountMode: 'explicit' });
    node.port.onmessage = (e: MessageEvent) => {
      if (e.data?.type === 'readings') this.receive(e.data.readings as PitchReading[]);
    };
    // An audio node is only run while something downstream listens: a silent path to the output.
    const sink = ctx.createGain();
    sink.gain.value = 0;
    node.connect(sink).connect(ctx.destination);
    if (source.kind === 'microphone') {
      // Raw sound: echo cancellation, noise suppression and level control all bend a sung tone.
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 } });
      const track = stream.getAudioTracks()[0];
      const latency = (track?.getSettings() as MediaTrackSettings & { latency?: number }).latency;
      this.inputLatency = Number.isFinite(latency) && latency! > 0 && latency! < 0.5 ? latency! : DEFAULT_INPUT_LATENCY;
      this.stream = stream;
      this.input = ctx.createMediaStreamSource(stream);
      this.input.connect(node);
    } else {
      // A recording sung to the score stands in for the microphone (design work and tests). It is
      // laid out on the music's own clock, so no latency applies.
      const data = await (await fetch(source.url)).arrayBuffer();
      const buffer = await ctx.decodeAudioData(data);
      const gain = ctx.createGain();
      gain.gain.value = 0.9;
      gain.connect(node);
      gain.connect(ctx.destination);
      this.recording = { buffer, player: null, gain };
      this.inputLatency = 0;
    }
    this.node = node;
    this.sink = sink;
    this.source = source;
    this.host.changed();
  }

  stop() {
    this.stopRecording();
    this.input?.disconnect();
    this.stream?.getTracks().forEach((t) => t.stop());
    this.recording?.gain.disconnect();
    this.node?.port.close();
    this.node?.disconnect();
    this.sink?.disconnect();
    this.node = this.sink = this.input = this.stream = this.recording = null;
    this.source = null;
    this.trace.live = null;
    this.host.changed();
  }

  /** The voice being sung: its notes (the score's own note objects), transposition and colour. */
  setTarget(notes: readonly TargetNote[], transpose: number, color: string | null) {
    this.trace.setTarget(notes, transpose);
    this.color = color;
  }

  /**
   * Playback started at `beat`. Going back (a new run, a loop coming round) or far ahead starts a new
   * trace; resuming where it stood, or a new tempo, carries the old one on. A recording starts with it.
   */
  playbackStarted(beat: number) {
    const last = this.trace.lastBeat();
    if (last === null || beat < last - 0.05 || beat > last + 8) this.trace.clear();
    const rec = this.recording;
    const source = this.source;
    if (!rec || source?.kind !== 'recording') return;
    this.stopRecording();
    const ctx = this.host.context();
    const at = this.host.timeAt(beat);
    if (at === null) return;
    const when = Math.max(ctx.currentTime + 0.01, at);
    const offset = (this.host.beatAt(when) ?? beat) * source.secPerBeat;
    if (offset >= rec.buffer.duration) return;
    const player = ctx.createBufferSource();
    player.buffer = rec.buffer;
    player.connect(rec.gain);
    player.start(when, offset);
    rec.player = player;
  }

  playbackStopped() {
    this.stopRecording();
  }

  private stopRecording() {
    const rec = this.recording;
    if (!rec?.player) return;
    try {
      rec.player.stop();
    } catch {
      /* already ended */
    }
    rec.player.disconnect();
    rec.player = null;
  }

  private receive(readings: PitchReading[]) {
    const delay = this.source?.kind === 'microphone' ? this.inputLatency + this.host.outputDelay() : 0;
    const spb = this.host.secPerBeat();
    for (const r of readings) this.trace.add(r, this.host.beatAt(r.time - delay), spb);
    this.host.changed();
  }
}
