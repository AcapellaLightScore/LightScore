import { stemGatePlan, type StemSegment, type Stems } from './singing';
import { countInClickTimes, playbackSchedule } from './rehearsal/schedule';
import { positionAt } from './rehearsal/controller';
import { secondsAt, beatAt, type PieceTiming } from './rehearsal/timeline';
import type { RehearsalState } from './rehearsal/contract';
import { serverToAudioTime } from './rehearsal/client-clock';
import type { NoteEvent, Score } from './score';
import { getBeatMarkers } from './score';
import { dynamicLevels } from './dynamics';
import { beatboxKit, loadBeatboxSamples } from './beatbox';

const DEFAULT_DUCKED_VOLUME = 0.25; // default level for non-soloed parts when at least one part is soloed
const RELEASE_TIME = 0.25;
const MIN_NOTE_DURATION_SEC = 0.02; // floor so a zero/near-zero-duration note can't collide two automation events at the same time
// Scheduling every remaining note in the piece synchronously, on every single play() call, doesn't
// scale: a note-dense score can be thousands of notes (5 audio nodes each), and BPM/transpose/seek/
// metronome changes all reschedule from scratch. Under enough simultaneous load the audio thread
// can't keep up and ctx.currentTime itself starts lagging real time -- which then poisons
// everything derived from it (the reported playback position, and therefore every future
// reschedule's math too). Instead, only ever schedule a bounded lookahead window of real time
// ahead of the current position, topped up incrementally as playback progresses (see tick()).
// Four seconds, not more (it was eight): a note laid ahead is already in the audio graph, and its
// filters are run through from then on, sounding or not. With the sung voice (a dozen nodes a
// note) eight seconds of a dense eight-voice piece overloaded the audio thread -- measured: its
// clock ran 7.5% slow, in stalls of up to 0.4 s, each one a gap in the sound; with four there are none.
const LOOKAHEAD_SEC = 4; // schedule this many seconds of audio ahead of the current position
// Never less than this ahead: what Play lays at once, and what a top-up that finds less (timers
// slowed to one a second in a background tab) fills up to straight away.
const LOOKAHEAD_REFILL_SEC = 3;
// Above that the horizon grows to LOOKAHEAD_SEC by at most this much per top-up, and is then kept
// there by a little every tick. Topping up five seconds of music in one go (as it was: every time
// the horizon had run down to LOOKAHEAD_REFILL_SEC) made hundreds to thousands of audio nodes in a
// single task -- measured on a slow phone's CPU: 30-90 ms with the piano and 240-440 ms with the
// sung voice, a visible hitch every five seconds, and with the voice the sound itself stalled.
const LOOKAHEAD_STEP_SEC = 0.5;
// clearSchedule() needs to fade a voice's gain to (near-)zero before stopping its oscillators --
// stopping a still-sounding oscillator with no ramp truncates the waveform mid-cycle, which is an
// audible click/pop. This just needs to be short enough that an early Stop/Pause/reschedule
// doesn't feel laggy.
const FADE_SEC = 0.01;
// The DynamicsCompressorNode holds the signal back by a fixed look-ahead (6 ms in Chrome and Safari).
const COMPRESSOR_DELAY_SEC = 0.006;
// Starting tones ("Anfangstöne"): each voice's tone one after another ("du du du"), one beat
// apart at the current tempo, then all of them together as the chord they make (two beats), then
// half a beat's breath before the count-in/music. Kept within sensible limits at extreme tempos.
function startToneTiming(bpm: number) {
  const beat = Math.min(Math.max(60 / bpm, 0.3), 1.0);
  return { spacing: beat, duration: beat * 0.8, chord: Math.max(beat * 2, 1.0), gap: beat * 0.5 };
}

/** How much extra lead time `count` starting tones (plus their chord) need before the count-in/music at `bpm`. */
export function startTonesLeadSec(count: number, bpm: number): number {
  if (!count) return 0;
  const t = startToneTiming(bpm);
  return count * t.spacing + (count > 1 ? t.chord : 0) + t.gap;
}

/** An audible "voice": whichever sources (oscillators, sample players) make up one note or click,
 *  sharing one gain node that controls its envelope/volume. clearSchedule() fades/stops a whole
 *  voice at once. */
interface Voice {
  sources: AudioScheduledSourceNode[];
  gain: GainNode;
  /** The context time by which all of its sources have stopped (see AudioEngine.forgetEnded). */
  until: number;
}

/** The playback sound, chosen per device: the sampled grand piano, a sustained sung "oo", or the
 *  voices sung with their lyrics (singing.ts) -- where those aren't ready, the "oo" stands in. */
export type Sound = 'piano' | 'voice' | 'sung';

// (The note functions below are exported for the sound check in the development notes; the app
// itself only uses them through AudioEngine.)

// ---- Sampled grand piano -------------------------------------------------------------------
// Salamander Grand Piano V3 (Alexander Holm, CC BY 3.0 -- see public/samples/piano/ATTRIBUTION.txt):
// one recording every third semitone from A1 to C7, so no note is pitch-shifted by more than one
// and a half semitones. Loaded once per page and shared by every AudioEngine (an AudioBuffer isn't
// tied to the context that decoded it). Until they're in -- or if they can't be loaded -- the
// synthesized piano below plays instead.
const SAMPLE_ROOTS = Array.from({ length: 22 }, (_, i) => 33 + i * 3);
const SAMPLE_LEVEL = 1.5; // matched in loudness to the other sounds (six voices, with the brightening below)
const SAMPLE_RELEASE_SEC = 0.09;
const PIANO_AIR_HZ = 2600; // high shelf: presence and sparkle
const PIANO_AIR_DB = 5;
const PIANO_BODY_HZ = 180; // low shelf: a little less boom in the bass
const PIANO_BODY_DB = -2; // time constant of the damper after note-off
// Every recording starts with a few milliseconds of silence (and an MP3 decoder may add its own
// padding in front), which would put each note audibly behind the light that marks it. Playback
// starts each recording this little before its attack instead, fading in over that time: starting
// cold on the room noise before the attack clicked, most audibly on chords.
const SAMPLE_PREROLL_SEC = 0.004;
type PianoSample = { root: number; buffer: AudioBuffer; onset: number };
let sampleBuffers: Map<number, PianoSample> | null = null;
let sampleLoad: Promise<void> | null = null;

export function loadPianoSamples(ctx: BaseAudioContext): Promise<void> {
  sampleLoad ??= (async () => {
    const base = `${import.meta.env.BASE_URL}samples/piano/`;
    const entries = await Promise.all(
      SAMPLE_ROOTS.map(async (midi) => {
        const res = await fetch(`${base}p${midi}.mp3`);
        if (!res.ok) throw new Error(`p${midi}.mp3: ${res.status}`);
        const buffer = await ctx.decodeAudioData(await res.arrayBuffer());
        return [midi, { root: midi, buffer, onset: attackOnset(buffer) }] as const;
      }),
    );
    sampleBuffers = new Map(entries);
  })().catch((err) => {
    sampleLoad = null; // try again with the next song
    console.warn('Piano samples unavailable, using the synthesized piano:', err);
  });
  return sampleLoad;
}

/** Where the recording's attack begins, in seconds (the first sample above 2% of its peak). */
function attackOnset(buffer: AudioBuffer): number {
  const data = buffer.getChannelData(0);
  const scan = Math.min(data.length, Math.round(buffer.sampleRate * 0.2));
  let peak = 0;
  for (let i = 0; i < scan; i++) peak = Math.max(peak, Math.abs(data[i]));
  for (let i = 0; i < scan; i++) {
    if (Math.abs(data[i]) > peak * 0.02) return Math.max(0, i / buffer.sampleRate - SAMPLE_PREROLL_SEC);
  }
  return 0;
}

export function nearestSample(midi: number): PianoSample | null {
  if (!sampleBuffers) return null;
  const clamped = Math.min(SAMPLE_ROOTS[SAMPLE_ROOTS.length - 1], Math.max(SAMPLE_ROOTS[0], midi));
  const root = SAMPLE_ROOTS[Math.round((clamped - SAMPLE_ROOTS[0]) / 3)];
  return sampleBuffers.get(root) ?? null;
}

/** One note of the sampled piano: the nearest recording, re-pitched, with a damper at note-off. */
export function playSampledNote(ctx: AudioContext, destination: AudioNode, startTime: number, duration: number, midi: number, sample: PianoSample): Voice {
  const source = ctx.createBufferSource();
  source.buffer = sample.buffer;
  source.playbackRate.value = Math.pow(2, (midi - sample.root) / 12);
  const gain = ctx.createGain();
  const noteOff = startTime + duration;
  gain.gain.setValueAtTime(0, startTime);
  gain.gain.linearRampToValueAtTime(SAMPLE_LEVEL, startTime + SAMPLE_PREROLL_SEC);
  gain.gain.setValueAtTime(SAMPLE_LEVEL, Math.max(noteOff, startTime + SAMPLE_PREROLL_SEC));
  gain.gain.setTargetAtTime(0, noteOff, SAMPLE_RELEASE_SEC);
  source.connect(gain).connect(destination);
  source.start(startTime, sample.onset);
  const stopTime = Math.min(noteOff + SAMPLE_RELEASE_SEC * 7, startTime + (sample.buffer.duration - sample.onset) / source.playbackRate.value);
  source.stop(stopTime);
  source.addEventListener('ended', () => {
    try {
      source.disconnect();
      gain.disconnect();
    } catch {
      // already disconnected
    }
  });
  return { sources: [source], gain, until: stopTime };
}

// ---- Sustained voice ("oo") ------------------------------------------------------------------
// For practising long notes, where a piano tone dies away: two slightly detuned buzzy sources (a
// small chorus) through the vowel formants of the starting-tone "du", without its consonant, with
// a singer's vibrato fading in on longer notes. Low voices get slightly darker formants.
const VOICE_LEVEL = 0.1; // a sustained tone sounds louder than a decaying one at the same peak -- matched by ear-level RMS

export function playVoiceNote(ctx: AudioContext, destination: AudioNode, startTime: number, duration: number, midi: number): Voice {
  const freq = midiToFreq(midi);
  const noteOff = startTime + duration;
  const darker = midi < 55 ? 0.9 : 1;
  const sources: OscillatorNode[] = [];
  const nodes: AudioNode[] = [];
  const mix = ctx.createGain();
  for (const detune of [-4, 4]) {
    const osc = ctx.createOscillator();
    osc.type = 'sawtooth';
    osc.frequency.value = freq;
    osc.detune.value = detune;
    osc.connect(mix);
    sources.push(osc);
  }
  if (duration > 0.55) {
    const lfo = ctx.createOscillator();
    lfo.frequency.value = 5.2;
    const depth = ctx.createGain();
    depth.gain.setValueAtTime(0, startTime);
    depth.gain.setValueAtTime(0, startTime + 0.3);
    depth.gain.linearRampToValueAtTime(freq * 0.0045, startTime + Math.min(duration, 0.9));
    lfo.connect(depth);
    for (const osc of sources) depth.connect(osc.frequency);
    sources.push(lfo);
    nodes.push(depth);
  }
  const out = ctx.createGain();
  for (const f of DU_FORMANTS) {
    const bp = ctx.createBiquadFilter();
    bp.type = 'bandpass';
    bp.frequency.value = f.freq * darker;
    bp.Q.value = f.freq / f.bw;
    const g = ctx.createGain();
    g.gain.value = f.gain * 3;
    mix.connect(bp).connect(g).connect(out);
    nodes.push(bp, g);
  }
  const body = ctx.createBiquadFilter();
  body.type = 'lowpass';
  body.frequency.value = Math.max(700, freq * 1.5);
  const bodyGain = ctx.createGain();
  bodyGain.gain.value = 0.6;
  mix.connect(body).connect(bodyGain).connect(out);
  nodes.push(mix, body, bodyGain);

  const amp = ctx.createGain();
  const onFormant = Math.exp(-(Math.log2(freq / DU_FORMANTS[0].freq) ** 2) / (2 * 0.35 ** 2));
  const peak = VOICE_LEVEL * (1 - 0.3 * onFormant);
  amp.gain.setValueAtTime(0, startTime);
  amp.gain.linearRampToValueAtTime(peak, startTime + Math.min(0.06, duration * 0.4));
  amp.gain.setValueAtTime(peak, Math.max(startTime + Math.min(0.06, duration * 0.4), noteOff - 0.02));
  amp.gain.setTargetAtTime(0, noteOff, 0.05);
  out.connect(amp).connect(destination);
  nodes.push(out, amp);
  for (const src of sources) {
    src.start(startTime);
    src.stop(noteOff + 0.35);
  }
  sources[0].addEventListener('ended', () => {
    for (const n of [...sources, ...nodes]) {
      try {
        n.disconnect();
      } catch {
        // already disconnected
      }
    }
  });
  return { sources, gain: amp, until: noteOff + 0.35 };
}

// ---- Room --------------------------------------------------------------------------------------
// A small, warm room for everything but the metronome: a generated impulse response (decaying
// noise that loses its highs as it decays, after a short pre-delay), so no file is needed.
const REVERB_SEND = 0.2;

export function makeRoomImpulse(ctx: BaseAudioContext): AudioBuffer {
  const seconds = 1.6;
  const rate = ctx.sampleRate;
  const length = Math.floor(rate * seconds);
  const impulse = ctx.createBuffer(2, length, rate);
  let seed = 7;
  const random = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) * 2 - 1;
  for (let ch = 0; ch < 2; ch++) {
    const data = impulse.getChannelData(ch);
    let low = 0;
    for (let i = 0; i < length; i++) {
      const t = i / rate;
      if (t < 0.012) continue;
      const damping = 0.35 + 0.6 * (t / seconds);
      low += (random() - low) * (1 - damping);
      data[i] = low * Math.exp(-t * 4.2);
    }
  }
  return impulse;
}

function midiToFreq(midi: number): number {
  return 440 * Math.pow(2, (midi - 69) / 12);
}

// Additive harmonic profile for the piano-test timbre: a fundamental plus a few overtones with
// decreasing gain, the 4th slightly sharp (ratio > 4) to mimic a real piano string's inharmonicity
// (stiff strings stretch overtones sharp of the ideal integer ratio -- part of what makes a piano
// sound like a piano rather than a pure additive tone).
const PIANO_HARMONICS: { ratio: number; gain: number; type: OscillatorType }[] = [
  { ratio: 1, gain: 1.0, type: 'triangle' },
  { ratio: 2, gain: 0.32, type: 'sine' },
  { ratio: 3, gain: 0.16, type: 'sine' },
  { ratio: 4.02, gain: 0.07, type: 'sine' },
];

/** Synthesizes a single plucked-piano-ish note; returns the voice so callers can track/stop it. */
export function playPianoNote(
  ctx: AudioContext,
  destination: AudioNode,
  startTime: number,
  duration: number,
  midi: number,
): Voice {
  const freq = midiToFreq(midi);
  // A real piano's low strings ring for seconds; its high strings decay in a fraction of a second
  // -- scaling the decay stage by pitch (rather than a fixed time for every note) is what makes
  // the difference between "piano-ish" and a generic synth tone most audible across a choir
  // arrangement's actual vocal range.
  const pitchDecayScale = Math.max(0.35, Math.min(1.8, 220 / freq));

  const oscillators: OscillatorNode[] = [];
  const harmonicGains: GainNode[] = [];
  for (const h of PIANO_HARMONICS) {
    const osc = ctx.createOscillator();
    osc.type = h.type;
    osc.frequency.setValueAtTime(freq * h.ratio, startTime);
    const g = ctx.createGain();
    g.gain.value = h.gain;
    oscillators.push(osc);
    harmonicGains.push(g);
  }

  const filter = ctx.createBiquadFilter();
  filter.type = 'lowpass';
  filter.frequency.setValueAtTime(Math.min(freq * 8, 9000), startTime);
  filter.frequency.exponentialRampToValueAtTime(Math.max(freq * 1.3, 350), startTime + 0.6 * pitchDecayScale);

  const ampGain = ctx.createGain();
  const attack = 0.004;
  const peak = 0.31;
  const noteOffTime = startTime + duration;

  // A hammer-struck string doesn't decay in one smooth curve -- there's a quick initial drop as
  // the strike transient dies away, then a much slower decay of the sustained ring. Modeling both
  // stages (rather than one exponential ramp straight to the sustain level) is the other main
  // piece of what reads as "piano" instead of a plucked/organ-like single-stage decay.
  const fastDecayTarget = peak * 0.55;
  const fastDecayTime = startTime + attack + 0.08;
  const slowDecayTarget = Math.max(peak * 0.12, 0.001);
  const slowDecayEnd = fastDecayTime + Math.min(duration, 1.1 * pitchDecayScale);

  ampGain.gain.setValueAtTime(0, startTime);
  ampGain.gain.linearRampToValueAtTime(peak, startTime + attack);
  ampGain.gain.exponentialRampToValueAtTime(fastDecayTarget, fastDecayTime);
  ampGain.gain.exponentialRampToValueAtTime(slowDecayTarget, slowDecayEnd);
  // This hold event must never land before slowDecayEnd -- Web Audio resolves automation events
  // in time order regardless of call order, so a setValueAtTime landing earlier than a pending
  // ramp's own end time pre-empts it: the value would hold flat and then jump straight to
  // slowDecayTarget instead of actually decaying, silently discarding the ramp above for most
  // notes (anything shorter than the decay stages, i.e. most of them).
  ampGain.gain.setValueAtTime(Math.max(slowDecayTarget, 0.001), Math.max(noteOffTime, slowDecayEnd));
  ampGain.gain.exponentialRampToValueAtTime(0.0001, noteOffTime + RELEASE_TIME);

  for (let i = 0; i < oscillators.length; i++) oscillators[i].connect(harmonicGains[i]).connect(filter);
  filter.connect(ampGain);
  ampGain.connect(destination);

  const stopTime = noteOffTime + RELEASE_TIME + 0.05;
  for (const osc of oscillators) {
    osc.start(startTime);
    osc.stop(stopTime);
  }

  // Stopping a source node doesn't disconnect the rest of its chain -- the downstream gain/filter
  // nodes stay wired into the graph (doing zero-output work) until something explicitly
  // disconnects them or the browser's GC eventually reclaims them. Over a note-dense piece (or
  // repeated reschedules, each rebuilding a batch of these) that adds up to a graph with far more
  // live nodes than are actually sounding, which is exactly what was making the audio clock itself
  // fall behind real time under load. Disconnect the whole chain the moment the primary oscillator
  // ends -- whether that's its natural stop time, or an early one from clearSchedule() preempting
  // it -- so the live graph stays bounded to what's actually still sounding.
  oscillators[0].addEventListener('ended', () => {
    for (const node of [...oscillators, ...harmonicGains, filter, ampGain]) {
      try {
        node.disconnect();
      } catch {
        // already disconnected
      }
    }
  });

  return { sources: oscillators, gain: ampGain, until: stopTime };
}

// Vowel "u" formants (Hz, relative level, bandwidth Hz) -- a dark, rounded "oo" that sits well
// under any voice range. F2 starts higher and glides down at the onset, which is what the ear
// hears as the "d" in "du".
const DU_FORMANTS = [
  { freq: 330, gain: 1.0, bw: 170 },
  { freq: 780, gain: 0.5, bw: 140 },
  { freq: 2400, gain: 0.06, bw: 200 },
];
const DU_F2_ONSET_HZ = 1650;

/** A sung "du": a buzzy glottal source through vowel formant filters, with a soft consonant onset and gentle vibrato. */
export function playDuNote(ctx: AudioContext, destination: AudioNode, startTime: number, duration: number, midi: number, level = 1): Voice {
  const freq = midiToFreq(midi);
  const source = ctx.createOscillator();
  source.type = 'sawtooth';
  // A sung note scoops very slightly into pitch rather than starting dead on it.
  source.frequency.setValueAtTime(freq * 0.985, startTime);
  source.frequency.exponentialRampToValueAtTime(freq, startTime + 0.06);
  // Vibrato only on longer notes (the chord), fading in like a singer's would.
  const lfo = ctx.createOscillator();
  lfo.frequency.value = 5.3;
  const lfoDepth = ctx.createGain();
  lfoDepth.gain.setValueAtTime(0, startTime);
  lfoDepth.gain.linearRampToValueAtTime(duration > 0.8 ? freq * 0.004 : 0, startTime + Math.min(duration, 0.7));
  lfo.connect(lfoDepth).connect(source.frequency);

  const mix = ctx.createGain();
  const nodes: AudioNode[] = [lfoDepth, mix];
  for (const [i, f] of DU_FORMANTS.entries()) {
    const bp = ctx.createBiquadFilter();
    bp.type = 'bandpass';
    bp.Q.value = f.freq / f.bw;
    bp.frequency.setValueAtTime(i === 1 ? DU_F2_ONSET_HZ : f.freq, startTime);
    if (i === 1) bp.frequency.exponentialRampToValueAtTime(f.freq, startTime + 0.07);
    const g = ctx.createGain();
    g.gain.value = f.gain * 3;
    source.connect(bp).connect(g).connect(mix);
    nodes.push(bp, g);
  }
  // A formant can sit below a high voice's fundamental, which would leave the note nearly silent --
  // a softened copy of the source keeps the pitch itself present in every range.
  const body = ctx.createBiquadFilter();
  body.type = 'lowpass';
  body.frequency.value = Math.max(700, freq * 1.5);
  const bodyGain = ctx.createGain();
  bodyGain.gain.value = 0.6;
  source.connect(body).connect(bodyGain).connect(mix);
  nodes.push(body, bodyGain);

  const amp = ctx.createGain();
  // Notes right on the first formant resonate loudest -- taken down a little so every voice's tone is about equally loud.
  const onFormant = Math.exp(-(Math.log2(freq / DU_FORMANTS[0].freq) ** 2) / (2 * 0.35 ** 2));
  const peak = 0.3 * level * (1 - 0.3 * onFormant);
  const end = startTime + duration;
  amp.gain.setValueAtTime(0, startTime);
  amp.gain.linearRampToValueAtTime(peak, startTime + 0.03);
  amp.gain.setValueAtTime(peak, Math.max(startTime + 0.03, end - 0.08));
  amp.gain.exponentialRampToValueAtTime(0.0001, end + 0.12);
  mix.connect(amp).connect(destination);
  nodes.push(amp);

  const stopTime = end + 0.17;
  for (const osc of [source, lfo]) {
    osc.start(startTime);
    osc.stop(stopTime);
  }
  source.addEventListener('ended', () => {
    for (const n of [source, lfo, ...nodes]) {
      try {
        n.disconnect();
      } catch {
        // already disconnected
      }
    }
  });
  return { sources: [source, lfo], gain: amp, until: stopTime };
}

function playClick(ctx: AudioContext, destination: AudioNode, startTime: number, accent: boolean): Voice {
  const osc = ctx.createOscillator();
  osc.type = 'square';
  osc.frequency.setValueAtTime(accent ? 1500 : 1000, startTime);
  const gain = ctx.createGain();
  const peak = accent ? 0.35 : 0.22;
  gain.gain.setValueAtTime(peak, startTime);
  gain.gain.exponentialRampToValueAtTime(0.0001, startTime + 0.04);
  osc.connect(gain).connect(destination);
  osc.start(startTime);
  osc.stop(startTime + 0.05);
  osc.addEventListener('ended', () => {
    try {
      osc.disconnect();
    } catch {
      // already disconnected
    }
    try {
      gain.disconnect();
    } catch {
      // already disconnected
    }
  });
  return { sources: [osc], gain, until: startTime + 0.05 };
}

// A percussion note (a clap, a stamp, a drum -- NoteEvent.unpitched): a short burst of noise
// through a band-pass, higher for the notes printed higher on the staff (cymbals, claps) and lower
// for those printed low (bass drum, stamping). One second of noise per context, reused.
const noiseBuffers = new WeakMap<BaseAudioContext, AudioBuffer>();
function playTap(ctx: AudioContext, destination: AudioNode, startTime: number, staffMidi: number, level: number): Voice {
  // A stamp or bass drum (printed low): a thump, felt more than heard.
  if (staffMidi <= 66) return playThump(ctx, destination, startTime, level);
  let noise = noiseBuffers.get(ctx);
  if (!noise) {
    noise = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate);
    const data = noise.getChannelData(0);
    for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
    noiseBuffers.set(ctx, noise);
  }
  const src = ctx.createBufferSource();
  src.buffer = noise;
  const filter = ctx.createBiquadFilter();
  filter.type = 'bandpass';
  // E4 (bottom line) ~ 400 Hz up to F5 (top line) ~ 3 kHz.
  filter.frequency.setValueAtTime(Math.min(6000, Math.max(150, 400 * Math.pow(2, (staffMidi - 64) / 6))), startTime);
  filter.Q.setValueAtTime(1.2, startTime);
  const gain = ctx.createGain();
  const peak = 0.5 * level;
  gain.gain.setValueAtTime(0.0001, startTime);
  if (staffMidi >= 75) {
    // A clap (printed high): several hands not quite together -- three quick bursts, then the room.
    for (const at of [0, 0.009, 0.018]) {
      gain.gain.exponentialRampToValueAtTime(peak, startTime + at + 0.002);
      gain.gain.exponentialRampToValueAtTime(peak * 0.25, startTime + at + 0.008);
    }
    gain.gain.exponentialRampToValueAtTime(0.0001, startTime + 0.11);
  } else {
    gain.gain.exponentialRampToValueAtTime(peak, startTime + 0.004);
    gain.gain.exponentialRampToValueAtTime(0.0001, startTime + 0.09);
  }
  src.connect(filter).connect(gain).connect(destination);
  src.start(startTime, Math.random() * 0.5);
  src.stop(startTime + 0.1);
  src.addEventListener('ended', () => {
    for (const node of [src, filter, gain]) {
      try {
        node.disconnect();
      } catch {
        // already disconnected
      }
    }
  });
  return { sources: [src], gain, until: startTime + 0.1 };
}

// One beatboxed hit (beatbox.ts): the recording as cut, its peak at -1 dBFS, played whole. Matched
// in loudness to the taps it stands in for.
const BEATBOX_LEVEL = 0.55;
export function playBeatboxHit(ctx: AudioContext, destination: AudioNode, startTime: number, buffer: AudioBuffer, level: number): Voice {
  const src = ctx.createBufferSource();
  src.buffer = buffer;
  const gain = ctx.createGain();
  gain.gain.value = BEATBOX_LEVEL * level;
  src.connect(gain).connect(destination);
  src.start(startTime);
  src.addEventListener('ended', () => {
    for (const node of [src, gain]) {
      try {
        node.disconnect();
      } catch {
        // already disconnected
      }
    }
  });
  return { sources: [src], gain, until: startTime + buffer.duration };
}

/** A stamp or bass drum: a low sine falling in pitch, with a little low noise for the floor. */
function playThump(ctx: AudioContext, destination: AudioNode, startTime: number, level: number): Voice {
  const osc = ctx.createOscillator();
  osc.type = 'sine';
  osc.frequency.setValueAtTime(120, startTime);
  osc.frequency.exponentialRampToValueAtTime(48, startTime + 0.12);
  const gain = ctx.createGain();
  gain.gain.setValueAtTime(0.0001, startTime);
  gain.gain.exponentialRampToValueAtTime(0.9 * level, startTime + 0.005);
  gain.gain.exponentialRampToValueAtTime(0.0001, startTime + 0.2);
  osc.connect(gain).connect(destination);
  osc.start(startTime);
  osc.stop(startTime + 0.22);
  osc.addEventListener('ended', () => {
    for (const node of [osc, gain]) {
      try {
        node.disconnect();
      } catch {
        // already disconnected
      }
    }
  });
  return { sources: [osc], gain, until: startTime + 0.22 };
}

export type PartMixState = 'normal' | 'muted' | 'solo';

// One audio context for the page's whole life, shared by every song's engine. A context may only
// make sound once the page has been touched (the browsers' autoplay rule) and takes a moment to get
// its output going; a new one per song started silent on a device following a rehearsal -- the
// song chosen on another device, nothing touched on this one -- and so sounded late by however
// long that took (up to a second), or not at all until someone tapped (iPhones).
let sharedContext: AudioContext | null = null;
let restingByChoice = false; // suspended on purpose after a long pause (see pause())
let activeEngine: AudioEngine | null = null;

function audioContext(): AudioContext {
  if (!sharedContext || sharedContext.state === 'closed') sharedContext = new AudioContext();
  return sharedContext;
}

/** Lets the sound start: browsers allow it only in answer to a touch, click or key -- called from those. */
export function unlockAudio() {
  const ctx = audioContext();
  if (ctx.state !== 'running' && !restingByChoice) void ctx.resume().catch(() => {});
}

/** Calls `listener` whenever the sound starts or stops being able to play. */
export function onAudioStateChange(listener: () => void) {
  audioContext().addEventListener('statechange', listener);
}

// After a pause this long the context rests (saving battery); the next Play wakes it.
const IDLE_SUSPEND_MS = 90_000;

export class AudioEngine {
  private ctx = audioContext();
  private output: AudioNode;
  private idleTimer: number | null = null;
  // Play() waiting for the context to run (see play()); and every play/pause/stop/dispose moves this
  // on, so a wait that has been overtaken does nothing when it ends.
  private waiting = false;
  private layToken = 0;
  // Where the music is on the wall clock: the local instant fromBeat sounds -- what the light
  // follows while the sound is held up (waiting).
  private wallStart = { ms: 0, beat: 0 };
  // The context's clock and the page's at the moment the schedule was laid (see clockDrift()).
  private anchor: { ctx: number; perf: number } | null = null;
  private masterGain: GainNode;
  private compressor: DynamicsCompressorNode;
  private metronomeGain: GainNode;
  private partGains = new Map<string, GainNode>();
  private sound: Sound;
  private scheduledVoices: Voice[] = [];
  private playStartCtxTime = 0;
  private playStartBeat = 0;
  private secPerBeat = 60 / 100;
  private playing = false;
  private pausedBeat = 0;
  private mixState = new Map<string, PartMixState>();
  private metronomeEnabled = false;
  private duckedVolume = DEFAULT_DUCKED_VOLUME;
  private score: Score;
  private pianoTone: { air: BiquadFilterNode; body: BiquadFilterNode }[] = [];
  private beatMarkers: ReturnType<typeof getBeatMarkers>;
  private dynamicLevel: (partId: string, beat: number) => number;
  private scheduledUpToBeat = 0; // notes/clicks with a beat before this have already been scheduled for the current play() session
  // Sung voices (Sound 'sung'): each part's phrases, laid by play() (see layStems) and as they arrive.
  private stems: Stems | null = null;
  private stemGains = new Map<string, GainNode>();
  private stemInputs = new Map<string, AudioNode>();
  private laidSegments = new Set<StemSegment>();

  constructor(score: Score, sound: Sound = 'piano') {
    activeEngine = this;
    this.score = score;
    this.sound = sound;
    if (sound === 'piano') void loadPianoSamples(this.ctx);
    if (sound === 'sung') void loadBeatboxSamples(this.ctx);
    this.beatMarkers = getBeatMarkers(score);
    this.dynamicLevel = dynamicLevels(score);
    this.masterGain = this.ctx.createGain();
    this.masterGain.gain.value = 0.9;

    // Doubled/unison voices (common in choir arrangements) stack gain and can clip; compress the bus instead.
    this.compressor = this.ctx.createDynamicsCompressor();
    this.compressor.threshold.value = -20;
    this.compressor.knee.value = 24;
    this.compressor.ratio.value = 8;
    this.compressor.attack.value = 0.003;
    this.compressor.release.value = 0.15;
    this.masterGain.connect(this.compressor);
    // A limiter last in line: many voices on one chord (or a unison) must never clip -- the old
    // synthesized sound did, measured at peaks of 1.15 with six voices.
    const limiter = this.ctx.createDynamicsCompressor();
    // Not quite instant: gripping within a millisecond distorted the attacks of full chords (heard
    // as a click on each new chord).
    limiter.threshold.value = -2;
    limiter.knee.value = 2;
    limiter.ratio.value = 20;
    limiter.attack.value = 0.003;
    limiter.release.value = 0.1;
    this.compressor.connect(limiter).connect(this.ctx.destination);
    this.output = limiter;

    // The room: a reverb send from the master bus straight into the compressor. The metronome
    // bypasses it (a click in a room just smears the beat).
    const send = this.ctx.createGain();
    send.gain.value = REVERB_SEND;
    const room = this.ctx.createConvolver();
    room.buffer = makeRoomImpulse(this.ctx);
    this.masterGain.connect(send).connect(room).connect(this.compressor);

    this.metronomeGain = this.ctx.createGain();
    this.metronomeGain.connect(this.compressor);

    // Voices stand across the stereo field like a choir seen from the front: the score's first
    // (usually highest) voice on the left, the last on the right.
    score.parts.forEach((part, i) => {
      const g = this.ctx.createGain();
      const pan = this.ctx.createStereoPanner();
      pan.pan.value = score.parts.length > 1 ? -0.45 + (0.9 * i) / (score.parts.length - 1) : 0;
      // The grand piano a little brighter: more of its hammer and overtones, a touch less boom.
      const air = this.ctx.createBiquadFilter();
      air.type = 'highshelf';
      air.frequency.value = PIANO_AIR_HZ;
      const body = this.ctx.createBiquadFilter();
      body.type = 'lowshelf';
      body.frequency.value = PIANO_BODY_HZ;
      this.pianoTone.push({ air, body });
      g.connect(air).connect(body).connect(pan).connect(this.masterGain);
      this.partGains.set(part.id, g);
      this.mixState.set(part.id, 'normal');
    });
    this.applyMix();
    this.applyTone();
  }

  /** The brightening is for the piano only; the sung "oo" stays as it is. */
  private applyTone() {
    const piano = this.sound === 'piano';
    for (const { air, body } of this.pianoTone) {
      air.gain.value = piano ? PIANO_AIR_DB : 0;
      body.gain.value = piano ? PIANO_BODY_DB : 0;
    }
  }

  setPartMixState(partId: string, state: PartMixState) {
    this.mixState.set(partId, state);
    this.applyMix();
  }

  /** Plays a single short tone at the given (already-transposed) pitch, for click-to-audition. */
  previewNote(midi: number) {
    if (this.ctx.state === 'suspended') this.ctx.resume();
    this.playNote(this.masterGain, this.ctx.currentTime, 0.5, midi);
  }

  /** Switches the playback sound; if playing, the rest of the piece is rescheduled with it. */
  setSound(sound: Sound) {
    if (sound === this.sound) return;
    this.sound = sound;
    if (sound === 'piano') void loadPianoSamples(this.ctx);
    if (sound === 'sung') void loadBeatboxSamples(this.ctx);
    this.applyTone();
    if (!this.canonical && this.playing && !this.isCountingIn()) this.play(this.scheduledBeat(), 60 / this.secPerBeat, this.lastTranspose);
  }

  /** A percussion note: with the sung voices a beatboxed hit (beatbox.ts) where one was recorded,
   *  otherwise the synthesized tap. */
  private playPercussion(destination: AudioNode, start: number, staffMidi: number, level: number): Voice {
    const hit = this.sound === 'sung' ? beatboxKit()?.pick(staffMidi) : null;
    return hit ? playBeatboxHit(this.ctx, destination, start, hit, level) : playTap(this.ctx, destination, start, staffMidi, level);
  }

  /** One note in the current sound (the synthesized piano stands in until the samples are loaded). */
  private playNote(destination: AudioNode, start: number, duration: number, midi: number, level = 1): Voice {
    if (level !== 1) {
      // The printed dynamic at this note (see dynamics.ts), as a fixed gain in front of the part's.
      const dyn = this.ctx.createGain();
      dyn.gain.value = level;
      dyn.connect(destination);
      destination = dyn;
    }
    if (this.sound === 'voice' || this.sound === 'sung') return playVoiceNote(this.ctx, destination, start, duration, midi);
    const sample = nearestSample(midi);
    if (sample) return playSampledNote(this.ctx, destination, start, duration, midi, sample);
    return playPianoNote(this.ctx, destination, start, duration, midi);
  }

  /**
   * The sung voices to play when the sound is 'sung' (null: none yet). Rescheduled when playing, so
   * a voice that has just finished rendering joins in where the music is.
   */
  setStems(stems: Stems | null) {
    if (stems === this.stems) return;
    const before = this.stems;
    this.stems = stems;
    // Waiting for the sound to be allowed: play() lays everything once it is.
    if (this.sound !== 'sung' || this.canonical || !this.playing || this.waiting) return;
    // More phrases of voices already singing: laid where the music is, nothing else touched.
    if (stems && before && [...stems.segments.keys()].every((id) => this.stemInputs.has(id) || !this.stemFor(id))) {
      this.laySegments();
      return;
    }
    // A voice joins (its stand-in notes make way), or the singing went: laid anew from here.
    if (!this.waiting && !this.isCountingIn()) this.play(this.scheduledBeat(), 60 / this.secPerBeat, this.lastTranspose);
  }

  /** Whether this part plays its sung recording: only at exactly the tempo and key it was sung at,
   *  and not in a rehearsal across devices (that schedules by its own tempo map). */
  private stemFor(partId: string): readonly StemSegment[] | null {
    const s = this.stems;
    if (this.sound !== 'sung' || !s || this.canonical) return null;
    if (Math.abs(s.bpm - 60 / this.secPerBeat) > 1e-6 || s.transpose !== this.lastTranspose) return null;
    const list = s.segments.get(partId);
    return list && list.length ? list : null;
  }

  /** Starts each part's sung phrases at the place play() starts from, into the part's channel. */
  private layStems() {
    this.stemGains.clear();
    this.stemInputs.clear();
    this.laidSegments.clear();
    this.laySegments();
  }

  /**
   * Lays the phrases not laid yet: a part's first through its own gain (the printed dynamics) and gate,
   * which its later phrases share. A phrase arriving late joins where the music is; while a voice's
   * next phrase is still being sung, that voice is silent there (its stand-in notes stay out).
   */
  private laySegments() {
    if (this.sound !== 'sung' || !this.stems) return;
    // The place in the recordings that sounds at playStartCtxTime.
    const offset = this.stems.offsetSec + this.playStartBeat * this.secPerBeat;
    for (const partId of this.stems.segments.keys()) {
      const segments = this.stemFor(partId);
      const destination = this.partGains.get(partId);
      if (!segments || !destination) continue;
      let input = this.stemInputs.get(partId);
      const gain = this.stemGains.get(partId) ?? this.ctx.createGain();
      try {
        if (!input) {
          gain.gain.value = this.dynamicLevel(partId, Math.max(0, this.playStartBeat));
          gain.connect(destination);
          input = this.stemGate(partId, gain);
          this.stemGains.set(partId, gain);
          this.stemInputs.set(partId, input);
        }
      } catch (err) {
        console.error('Skipping a sung voice that could not be started:', partId, err);
        continue;
      }
      for (const segment of segments) {
        if (this.laidSegments.has(segment)) continue;
        this.laidSegments.add(segment);
        // When the phrase's first sample would sound; started later (it arrived late), it starts inside.
        const due = this.playStartCtxTime + segment.start - offset;
        const at = Math.max(due, this.playStartCtxTime, this.ctx.currentTime + 0.02);
        const into = at - due;
        if (into >= segment.buffer.duration) continue;
        try {
          const source = this.ctx.createBufferSource();
          source.buffer = segment.buffer;
          source.connect(input);
          source.start(at, into);
          this.scheduledVoices.push({ sources: [source], gain, until: due + segment.buffer.duration });
        } catch (err) {
          console.error('Skipping a sung phrase that could not be started:', partId, err);
        }
      }
    }
  }

  /** A gate before a sung voice's channel: open around its notes, closed in its rests (the
   *  renderer breathes or hums there), with a short break before each new syllable
   *  (stemGatePlan in singing.ts). */
  private stemGate(partId: string, destination: AudioNode): AudioNode {
    const FADE = 0.03, DIP = 0.05;
    const from = this.playStartCtxTime;
    const shift = from - this.playStartBeat * this.secPerBeat;
    const { open, dips } = stemGatePlan(this.score, partId, this.secPerBeat);
    const gate = this.ctx.createGain();
    const initial = open.some(([a, b]) => a + shift <= from && from < b + shift) ? 1 : 0;
    gate.gain.value = initial;
    gate.gain.setValueAtTime(initial, from);
    let d = 0;
    for (const [a0, b0] of open) {
      const a = a0 + shift, b = b0 + shift;
      if (b <= from) continue;
      if (a > from) {
        gate.gain.setValueAtTime(0, a);
        gate.gain.linearRampToValueAtTime(1, a + FADE);
      }
      for (; d < dips.length && dips[d].at + shift < b; d++) {
        // Before a consonant the break comes earlier, so a sung "d" keeps its place before the beat.
        const at = dips[d].at + shift - (dips[d].vowel ? 0 : 0.04);
        if (at - DIP <= Math.max(from, a + FADE)) continue;
        gate.gain.setValueAtTime(1, at - DIP);
        gate.gain.linearRampToValueAtTime(0, at - DIP / 2);
        gate.gain.linearRampToValueAtTime(1, at + 0.01);
      }
      gate.gain.setValueAtTime(1, b);
      gate.gain.linearRampToValueAtTime(0, b + FADE);
    }
    gate.connect(destination);
    return gate;
  }

  setMetronomeEnabled(enabled: boolean) {
    this.metronomeEnabled = enabled;
    if (!this.playing) return;
    if (this.isCountingIn()) {
      // Root cause of a reported "metronome shows on but stays silent, and won't toggle" bug:
      // a full reschedule here (clearSchedule() + a fresh "now + 0.06" start) would cut the
      // still-sounding count-in short and lose the synced instant every other device is still
      // counting down to, so it's deliberately skipped -- but the flag change was then just
      // dropped, not actually deferred. tick()'s ordinary lookahead top-up does NOT pick it up:
      // its horizon check is keyed on scheduledUpToBeat, which the *initial* play() call already
      // pushed up to LOOKAHEAD_SEC (8s) ahead using whatever metronomeEnabled was at that time --
      // scheduleMetronomeInRange's range starts from that same already-advanced point, so every
      // beat marker before it is silently skipped forever, never revisited. Toggling during a
      // count-in produced up to 8 seconds of silence (toggling on) or up to 8 seconds of clicks
      // that wouldn't stop (toggling off) once the count-in ended. Deferring the reschedule and
      // applying it from tick() the moment the count-in actually ends (see below) fixes this
      // without disturbing the count-in itself.
      this.pendingMetronomeReschedule = true;
      return;
    }
    if(!this.canonical)this.play(this.scheduledBeat(), 60 / this.secPerBeat, this.lastTranspose);
  }

  /** Volume (0-1) for non-soloed parts while at least one part has its Solo button active. */
  setDuckedVolume(level: number) {
    this.duckedVolume = level;
    this.applyMix();
  }

  getBpm() {
    return 60 / this.secPerBeat;
  }

  private applyMix() {
    const anySolo = Array.from(this.mixState.values()).some((s) => s === 'solo');
    const now = this.ctx.currentTime;
    for (const [partId, gain] of this.partGains) {
      const state = this.mixState.get(partId) ?? 'normal';
      let level = 1;
      if (state === 'muted') level = 0;
      else if (anySolo && state !== 'solo') level = this.duckedVolume;
      gain.gain.setTargetAtTime(level, now, 0.03);
    }
  }

  private lastTranspose = 0;
  private startTonesEndCtxTime = 0;
  private lastCountInBeats = 0; // set by play(); isCountingIn() needs this to tell "pre-roll before a count-in" apart from "pre-roll before a plain synced Play"
  // Set by setMetronomeEnabled() when a toggle arrives mid-count-in and the reschedule it would
  // normally do has to wait until the count-in actually ends -- see its comment for why.
  private pendingMetronomeReschedule = false;

  private clearSchedule(at = this.ctx.currentTime) {
    const now = Math.max(this.ctx.currentTime,at);
    for (const voice of this.scheduledVoices) {
      try {
        // Fade from wherever the gain currently is down to (near-)zero before stopping, instead
        // of cutting the oscillator off mid-waveform -- an abrupt stop() on a still-sounding node
        // is an audible click/pop. cancelAndHoldAtTime freezes whatever automation curve was in
        // progress at its current value so the fade starts smoothly from there, not from
        // whatever the *next* scheduled automation event would have been.
        voice.gain.gain.cancelAndHoldAtTime(now);
        voice.gain.gain.linearRampToValueAtTime(0.0001, now + FADE_SEC);
      } catch {
        // already disconnected/errored -- fall through and still try to stop the oscillators
      }
      for (const osc of voice.sources) {
        try {
          osc.stop(now + FADE_SEC);
        } catch {
          // already stopped
        }
      }
    }
    this.scheduledVoices = [];
  }

  /**
   * `startAtEpochMs`, when given, is a shared wall-clock instant (e.g. from a multi-device sync
   * broadcast) to start at, translated into this device's own AudioContext clock -- rather than
   * the default "as soon as possible" (`ctx.currentTime + 0.06`). If that instant has already
   * passed (slow delivery, a device joining mid-song), playback joins already in progress from
   * wherever it would be right now instead of starting late from `fromBeat`.
   *
   * `countInBeats` (spaced `countInPulseBeats` quarter-beats apart, e.g. 0.5 for a 6/8 measure's
   * dotted-eighth pulse), when > 0, schedules that many metronome-style clicks (first one
   * accented) ending exactly at the music's start instant -- a synced "Einzählen." If there isn't
   * actually room before that instant (a late-joining/late-delivered device with no lead time to
   * spare), the count-in is silently skipped and playback just starts as scheduled, same
   * principle as the "join already in progress" branch above.
   */
  play(fromBeat: number, bpm: number, transposeSemitones: number, startAtEpochMs?: number, countInBeats = 0, countInPulseBeats = 1, startTones: number[] = []) {
    this.pendingMetronomeReschedule = false; // this call is itself a full reschedule -- nothing left deferred
    this.clearSchedule();
    this.cancelIdleRest();
    const token = ++this.layToken;
    if (this.ctx.state !== 'running') {
      // The context isn't running (not yet allowed, waking from a rest, or interrupted by the
      // system): its clock stands still until it does, so a schedule laid now would sound late by
      // however long that takes. It is laid once the context runs, from the shared instant -- a
      // late start joins at the right place. Meanwhile the light follows the wall clock.
      restingByChoice = false;
      this.secPerBeat = Number.isFinite(bpm) && bpm > 0 ? 60 / bpm : this.secPerBeat;
      // (Alone, without a shared instant, the music starts when the sound can -- the light waits.)
      this.wallStart = { ms: startAtEpochMs ?? Number.POSITIVE_INFINITY, beat: fromBeat };
      this.playing = true;
      this.waiting = true;
      this.anchor = null;
      // Laid the moment the context runs, whatever lets it: this resume(), or a later one from a
      // touch (a resume() asked for without a touch may never settle).
      const lay = () => {
        if (token !== this.layToken || !this.playing) this.ctx.removeEventListener('statechange', lay);
        else if (this.ctx.state === 'running') {
          this.ctx.removeEventListener('statechange', lay);
          this.play(fromBeat, bpm, transposeSemitones, startAtEpochMs, countInBeats, countInPulseBeats, startTones);
        }
      };
      this.ctx.addEventListener('statechange', lay);
      void this.ctx.resume().then(lay).catch(() => {});
      return;
    }
    this.waiting = false;
    // A non-finite/non-positive bpm would make every downstream time calculation NaN/Infinity;
    // fall back to the last known-good tempo rather than propagating that into the scheduling
    // below (see scheduleRange()'s per-note guard for why a single bad value must never abort the
    // whole loop).
    this.secPerBeat = Number.isFinite(bpm) && bpm > 0 ? 60 / bpm : this.secPerBeat;
    this.lastTranspose = transposeSemitones;
    this.lastCountInBeats = countInBeats + startTones.length;
    const now = this.ctx.currentTime;
    if (startAtEpochMs != null) {
      // Handed to the output early by its latency, so every device sounds at the shared instant.
      const deltaSec = (startAtEpochMs - Date.now()) / 1000 - this.outputDelay();
      if (deltaSec > 0) {
        this.playStartCtxTime = now + deltaSec;
        this.playStartBeat = fromBeat;
      } else {
        this.playStartCtxTime = now;
        this.playStartBeat = fromBeat + -deltaSec / this.secPerBeat;
      }
    } else {
      this.playStartCtxTime = now + 0.06;
      this.playStartBeat = fromBeat;
    }
    this.playing = true;
    this.wallStart = { ms: Date.now() + (this.playStartCtxTime - now) * 1000 + this.outputDelay() * 1000, beat: this.playStartBeat };
    this.anchor = this.clockPair();
    this.visualClock = null; // the context may have been suspended in between: measure afresh
    this.scheduledUpToBeat = this.playStartBeat;
    this.startTonesEndCtxTime = 0;
    if (startTones.length) {
      // Starting tones: each voice's first note, top voice first, one after another, ending a
      // short breath before the count-in (or the music) -- see startTonesLeadSec().
      const countInSec = countInBeats * countInPulseBeats * this.secPerBeat;
      const timing = startToneTiming(bpm);
      const end = this.playStartCtxTime - countInSec - timing.gap;
      const first = this.playStartCtxTime - countInSec - startTonesLeadSec(startTones.length, bpm);
      // Same rule as the count-in below: skipped entirely if there's no room left (a late joiner).
      if (first > now + 0.05) {
        const chordAt = first + startTones.length * timing.spacing;
        // Quieter per voice in the chord, so it sums to about the loudness of a single tone.
        const chordLevel = 1 / Math.sqrt(startTones.length);
        startTones.forEach((midi, i) => {
          try {
            const pitch = midi + transposeSemitones;
            this.scheduledVoices.push(playDuNote(this.ctx, this.masterGain, first + i * timing.spacing, timing.duration, pitch));
            if (startTones.length > 1) this.scheduledVoices.push(playDuNote(this.ctx, this.masterGain, chordAt, timing.chord - 0.15, pitch, chordLevel));
          } catch (err) {
            console.error('Skipping a starting tone that could not be scheduled:', err);
          }
        });
        this.startTonesEndCtxTime = end;
      }
    }
    if (countInBeats > 0) {
      const pulseSec = countInPulseBeats * this.secPerBeat;
      if (this.playStartCtxTime - countInBeats * pulseSec > now + 0.05) {
        for (let i = 0; i < countInBeats; i++) {
          const clickTime = this.playStartCtxTime - (countInBeats - i) * pulseSec;
          try {
            this.scheduledVoices.push(playClick(this.ctx, this.metronomeGain, clickTime, i === 0));
          } catch (err) {
            console.error('Skipping a count-in click that could not be scheduled:', err);
          }
        }
      }
    }
    this.layStems();
    // The initial schedule must scan from the very start of the piece, not just from fromBeat:
    // a long-held note that started earlier but is still sounding at fromBeat (seeking/starting
    // into its middle) needs to be picked up too, not just notes that start at-or-after it. Every
    // later top-up from tick() can then safely range-limit its scan, since anything overlapping an
    // earlier window was already handled by this call or a previous top-up.
    this.scheduleAhead(true);
  }

  private canonical: {state:RehearsalState;timing:PieceTiming;offset:number;server:number;audio:number;through:number;beat?:number;wrapped?:boolean} | null = null;
  private previousCanonical: typeof this.canonical = null;
  outputLatencyOffsetMs = 0;
  sharedClockReady?: () => boolean;
  get context() {return this.ctx;}
  /** Canonical scheduling uses the shared tempo map and explicit effective instant.
   * Existing voices survive until that instant; future voices are faded/cancelled there. */
  sharedClickTimes:number[]=[];
  scheduleShared(state:RehearsalState,timing:PieceTiming,now:number,offset:number,pitches:number[]) {
    const decision=playbackSchedule(state,now,timing);
    const at=serverToAudioTime(decision.effectiveAt,offset,{state:this.ctx.state,currentTime:this.ctx.currentTime,outputLatency:this.ctx.outputLatency,baseLatency:this.ctx.baseLatency,getOutputTimestamp:()=>{const t=this.ctx.getOutputTimestamp?.()??{};return {contextTime:t.contextTime??0,performanceTime:t.performanceTime??0};}})-this.outputLatencyOffsetMs/1000;
    this.clearSchedule(at);
    this.previousCanonical=this.canonical;
    this.canonical={state,timing,offset,server:decision.effectiveAt,audio:at,through:0};
    this.cancelIdleRest();this.playing=decision.playing;this.waiting=this.ctx.state!=='running';
    this.pausedBeat=decision.beat;this.lastTranspose=state.transposition;
    this.metronomeEnabled=state.metronome;
    const audioAt=(server:number)=>at+(server-decision.effectiveAt)/1000;
    if(decision.startingTones && decision.startingTones.until>decision.effectiveAt){
      const {from,until}=decision.startingTones;
      const start=Math.max(this.ctx.currentTime,audioAt(Math.max(from,decision.effectiveAt)));
      for(const pitch of pitches)this.scheduledVoices.push(playDuNote(this.ctx,this.masterGain,start,Math.max(.02,(until-Math.max(decision.effectiveAt,from))/1000),pitch+state.transposition,1/Math.sqrt(Math.max(1,pitches.length))));
    }
    this.sharedClickTimes=[];
    if(decision.countIn){
      const measure=timing.measures.findLast(m=>m.startBeat<=state.anchor.beat)??timing.measures[0];
      const localBpm=(timing.tempos.findLast(p=>p.beat<=state.anchor.beat)?.bpm??timing.baseBpm)*state.bpm/timing.baseBpm;
      const pulse=60000/localBpm*4/(measure?.beatType??4);
      for(const time of countInClickTimes(decision.countIn.from,decision.countIn.until,pulse,decision.effectiveAt)) {
        this.sharedClickTimes.push(time);
        this.scheduledVoices.push(playClick(this.ctx,this.metronomeGain,audioAt(time),Math.abs(time-decision.countIn.from)<.001));
      }
    }
    this.fillShared();
    return {serverTime:decision.musicAt,audioTime:audioAt(decision.musicAt)};
  }
  /** Compare the live output mapping with the mapping used to lay this schedule.
   * Visual light/compressor compensation must never drive audio corrections. */
  sharedDriftMs(now:number,offset:number,performanceTime=performance.now(),timeOrigin=performance.timeOrigin) {
    const c=this.canonical;if(!c)return 0;
    const mapped=serverToAudioTime(now,offset,this.ctx,performanceTime,timeOrigin)-this.outputLatencyOffsetMs/1000;
    return (mapped-(c.audio+(now-c.server)/1000))*1000;
  }
  private sharedServerNow(c= this.canonical!) {return c.server+(this.ctx.currentTime-c.audio-this.outputDelay()-this.outputLatencyOffsetMs/1000)*1000;}
  private fillShared() {
    const c=this.canonical;if(!c || this.sharedClockReady?.()===false)return;this.waiting=this.ctx.state!=='running';if(this.waiting)return;
    this.forgetEnded();
    this.waiting=false;
    const {state:s,timing:t}=c;
    if(s.status!=='playing' && s.status!=='countingIn')return;
    const musicAt=Math.max(s.anchor.serverTime,s.countInUntil??0,s.startingTonesUntil??0,c.server);
    // Keep elapsed milliseconds and the musical cursor across refills and wraps.
    let from=Math.max(c.through,musicAt-c.server);
    let beat=c.beat ?? positionAt(s,c.server+from,t);
    const horizon=Math.max(0,this.sharedServerNow(c)-c.server)+LOOKAHEAD_SEC*1000;
    const scale=t.baseBpm/s.bpm;
    let wrapped=c.wrapped??false;
    let guard=0;
    while(from<horizon && guard++<512){
      const end=s.loop.enabled ? s.loop.endBeat??t.totalBeats : t.totalBeats;
      if(beat>=end){if(!s.loop.enabled)break;beat=s.loop.startBeat??0;wrapped=true;}
      const endTime=from+(secondsAt(end,t)-secondsAt(beat,t))*scale*1000;
      const until=Math.min(horizon,endTime);
      const endBeat=until>=endTime ? end : Math.min(end,beatAt(secondsAt(beat,t)+(until-from)/1000/scale,t));
      const audioAt=(b:number)=>c.audio+from/1000+(secondsAt(b,t)-secondsAt(beat,t))*scale;
      for(const note of this.score.notes){
        if(note.startBeat>=endBeat || note.startBeat+note.durationBeats<=beat)continue;
        // Only pick up held notes at a new schedule/loop start, never at a lookahead refill.
        if(note.startBeat<beat && from!==musicAt-c.server && !wrapped)continue;
        const gain=this.partGains.get(note.partId);if(!gain)continue;
        const start=Math.max(this.ctx.currentTime,audioAt(Math.max(beat,note.startBeat)));
        const finish=audioAt(Math.min(end,note.startBeat+note.durationBeats));
        if(finish<=start)continue;
        const level=this.dynamicLevel(note.partId,note.startBeat);
        this.scheduledVoices.push(note.unpitched?this.playPercussion(gain,start,note.midi,level):this.playNote(gain,start,finish-start,note.midi+s.transposition,level));
      }
      if(s.metronome)for(const marker of this.beatMarkers)
        if(marker.beat>=beat && marker.beat<endBeat)this.scheduledVoices.push(playClick(this.ctx,this.metronomeGain,Math.max(this.ctx.currentTime,audioAt(marker.beat)),marker.isDownbeat));
      if(until>=endTime){
        beat=s.loop.enabled ? s.loop.startBeat??0 : end;
        // Relative times retain sub-millisecond progress even at epoch-scale anchors.
        from=endTime;wrapped=s.loop.enabled;
        if(!s.loop.enabled)break;
      }else{from=until;beat=endBeat;wrapped=false;}
    }
    c.through=from;c.beat=beat;c.wrapped=wrapped;
  }

  /** True while the starting tones of the most recent play() are still sounding. */
  isPlayingStartTones(): boolean {
    if(this.canonical){const c=this.canonical,now=this.sharedServerNow(c);return now>=c.server && (c.state.startingTonesUntil??0)>now;}
    return this.playing && !this.waiting && this.heardTime() < this.startTonesEndCtxTime;
  }

  /** True while a count-in (or starting tones) scheduled by the most recent play() is still sounding, before the actual music starts. */
  isCountingIn(): boolean {
    if(this.canonical){const c=this.canonical,now=this.sharedServerNow(c);return now>=c.server && Math.max(c.state.countInUntil??0,c.state.startingTonesUntil??0)>now;}
    return this.playing && !this.waiting && this.lastCountInBeats > 0 && this.heardTime() < this.playStartCtxTime;
  }

  /**
   * Tops up the schedule as playback progresses. Called several times a second while playing (its
   * own timer in main.ts, which keeps firing in a background tab) -- each call lays only the little
   * that has come into the lookahead since the last one (see scheduleAhead).
   */
  tick() {
    if(this.canonical){this.fillShared();return;}
    if (!this.playing || this.waiting) return;
    if (this.pendingMetronomeReschedule && !this.isCountingIn()) {
      // The count-in that blocked this in setMetronomeEnabled() has now actually finished --
      // apply the deferred toggle with a full reschedule, same as the normal (not-counting-in)
      // path would have done immediately.
      this.pendingMetronomeReschedule = false;
      if(!this.canonical)this.play(this.scheduledBeat(), 60 / this.secPerBeat, this.lastTranspose);
      return;
    }
    this.scheduleAhead(false);
  }

  /**
   * Lays the notes (and clicks) up to the lookahead's horizon. Play lays LOOKAHEAD_REFILL_SEC at
   * once -- no more, so the music starts promptly -- and the top-ups then take the horizon out to
   * LOOKAHEAD_SEC in small steps and keep it there: a little work on every tick rather than a
   * burst every few seconds. A top-up that finds less than LOOKAHEAD_REFILL_SEC ahead (the timer
   * slowed in a background tab) fills up to there at once, as before.
   */
  private scheduleAhead(includeAlreadySounding: boolean) {
    const now = this.scheduledBeat();
    const aheadSec = (this.scheduledUpToBeat - now) * this.secPerBeat;
    const reachSec = includeAlreadySounding || aheadSec < LOOKAHEAD_REFILL_SEC ? LOOKAHEAD_REFILL_SEC + (includeAlreadySounding ? 0 : LOOKAHEAD_STEP_SEC) : Math.min(LOOKAHEAD_SEC, aheadSec + LOOKAHEAD_STEP_SEC);
    const targetBeat = now + reachSec / this.secPerBeat;
    this.forgetEnded();
    if (targetBeat <= this.scheduledUpToBeat && !includeAlreadySounding) return;
    const fromBeatExclusive = includeAlreadySounding ? -Infinity : this.scheduledUpToBeat;
    this.scheduleNotesInRange(fromBeatExclusive, targetBeat);
    if (this.metronomeEnabled) this.scheduleMetronomeInRange(fromBeatExclusive, targetBeat);
    this.scheduledUpToBeat = Math.max(this.scheduledUpToBeat, targetBeat);
  }

  /**
   * Lets go of the voices that have sounded: kept, every note ever played stayed in the list (and
   * its audio nodes in memory) until the next Pause, which then went through all of them -- after
   * a few minutes of a dense piece, tens of thousands.
   */
  private forgetEnded() {
    const now = this.ctx.currentTime;
    const voices = this.scheduledVoices;
    let kept = 0;
    for (let i = 0; i < voices.length; i++) if (voices[i].until > now) voices[kept++] = voices[i];
    voices.length = kept;
  }

  // The notes in the order they are laid: by start, those that can't be scheduled left out.
  private laidOrder: NoteEvent[] | null = null;

  /**
   * The score's notes sorted by start (those starting together in the score's order), without any
   * whose start or length isn't a finite number. The score's own list is not always in that order:
   * with swing, a note written at b + 5/8 sounds at b + 3/4, after the triplet written behind it at
   * b + 2/3. Laid a little at a time, a note out of order would fall behind a top-up's range and
   * never be laid -- as it already could, more rarely, at the edge of the five-second top-ups.
   */
  private notesInOrder(): NoteEvent[] {
    return (this.laidOrder ??= this.score.notes.filter((n) => Number.isFinite(n.startBeat) && Number.isFinite(n.durationBeats)).sort((a, b) => a.startBeat - b.startBeat));
  }

  /** The first of notesInOrder() that starts at or after `beat`. */
  private firstNoteFrom(beat: number): number {
    const notes = this.notesInOrder();
    let lo = 0;
    let hi = notes.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (notes[mid].startBeat < beat) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  /** The notes (notesInOrder) and this.beatMarkers are sorted ascending by beat, so each top-up
   *  resumes scanning where the last one left off rather than rescanning from zero. */
  private scheduleNotesInRange(fromBeatExclusive: number, toBeatExclusive: number) {
    const notes = this.notesInOrder();
    for (let i = this.firstNoteFrom(fromBeatExclusive); i < notes.length; i++) {
      const note = notes[i];
      if (note.startBeat >= toBeatExclusive) break;
      // A note with a non-finite (or otherwise unschedulable) start/duration -- e.g. from a
      // malformed source file -- would make `start`/`dur` below NaN or Infinity, which Web Audio
      // rejects by throwing synchronously. Skip anything unschedulable up front, and
      // belt-and-suspenders wrap the actual scheduling call too, so one bad note can never take
      // the rest of the piece down with it.
      if (!Number.isFinite(note.startBeat) || !Number.isFinite(note.durationBeats)) continue;
      if (note.startBeat + note.durationBeats <= this.playStartBeat) continue;
      const start = this.playStartCtxTime + Math.max(0, note.startBeat - this.playStartBeat) * this.secPerBeat;
      const dur = Math.max(MIN_NOTE_DURATION_SEC, note.durationBeats * this.secPerBeat);
      const gainNode = this.partGains.get(note.partId);
      if (!gainNode) continue;
      const stemGain = this.stemGains.get(note.partId);
      if (stemGain) {
        // A sung voice plays its recording; its notes only carry the printed dynamics to it.
        try {
          stemGain.gain.setTargetAtTime(this.dynamicLevel(note.partId, note.startBeat), start, 0.05);
        } catch (err) {
          console.error('Skipping a dynamic that could not be scheduled:', note, err);
        }
        continue;
      }
      try {
        const level = this.dynamicLevel(note.partId, note.startBeat);
        this.scheduledVoices.push(note.unpitched ? this.playPercussion(gainNode, start, note.midi, level) : this.playNote(gainNode, start, dur, note.midi + this.lastTranspose, level));
      } catch (err) {
        console.error('Skipping a note that could not be scheduled:', note, err);
      }
    }
  }

  private scheduleMetronomeInRange(fromBeatExclusive: number, toBeatExclusive: number) {
    for (const marker of this.beatMarkers) {
      if (marker.beat < fromBeatExclusive) continue;
      if (marker.beat >= toBeatExclusive) break;
      if (!Number.isFinite(marker.beat) || marker.beat < this.playStartBeat) continue;
      const start = this.playStartCtxTime + (marker.beat - this.playStartBeat) * this.secPerBeat;
      try {
        this.scheduledVoices.push(playClick(this.ctx, this.metronomeGain, start, marker.isDownbeat));
      } catch (err) {
        console.error('Skipping a metronome click that could not be scheduled:', marker, err);
      }
    }
  }

  pause() {
    this.pausedBeat = this.getCurrentBeat();
    // Suspending the context freezes its clock but does NOT cancel already-scheduled oscillators
    // -- they just wait. If anything later resumes the context (previewNote() does, to audition a
    // clicked note while paused), those old notes would suddenly fire in a burst, sounding like
    // playback had resumed on its own. Clearing the schedule here removes that risk entirely; the
    // resume-from-pause path always goes through play(), which reschedules from scratch anyway.
    this.clearSchedule();
    this.layToken++;
    this.waiting = false;
    // The context keeps running through a pause, so the next Play (here, or another device's in a
    // rehearsal) starts right on time; it only rests after a long one, to save the battery.
    this.cancelIdleRest();
    this.idleTimer = window.setTimeout(() => {
      this.idleTimer = null;
      if (activeEngine === this && !this.playing) {
        restingByChoice = true;
        void this.ctx.suspend().catch(() => {});
      }
    }, IDLE_SUSPEND_MS);
    this.playing = false;
  }

  private cancelIdleRest() {
    if (this.idleTimer !== null) clearTimeout(this.idleTimer);
    this.idleTimer = null;
  }

  stop() {
    this.canonical=null;this.previousCanonical=null;
    this.clearSchedule();
    this.layToken++;
    this.waiting = false;
    this.pausedBeat = 0;
    this.playing = false;
  }

  isPlaying() {
    if(this.canonical){
      const c=this.canonical,now=this.sharedServerNow(c);
      if(c.state.status==='playing'||c.state.status==='countingIn')return c.state.endsAt===null || now<c.state.endsAt;
      const previous=this.previousCanonical;
      return !!previous && now<c.server && (previous.state.status==='playing'||previous.state.status==='countingIn');
    }
    return this.playing;
  }

  /** Stops everything and lets go of the output -- called when another song replaces this one. */
  dispose() {
    this.clearSchedule();
    this.layToken++;
    this.cancelIdleRest();
    this.waiting = false;
    this.playing = false;
    this.output.disconnect();
    if (activeEngine === this) activeEngine = null;
  }

  /** Playing, but the browser holds the sound up (it needs a touch to let it start). */
  isHeldUp(): boolean {
    return this.playing && this.waiting;
  }

  /**
   * How far the context's clock has moved from the page's since the schedule was laid, in seconds
   * (negative: the sound has fallen behind -- its output stalled, or its clock runs slow). The
   * schedule assumes the two move together; a rehearsal re-lays it when they part (main.ts).
   */
  clockDrift(): number {
    if (!this.playing || this.waiting || !this.anchor) return 0;
    const now = this.clockPair();
    return now.ctx - this.anchor.ctx - (now.perf - this.anchor.perf) / 1000;
  }

  /** The context's time and the page's (ms) at one moment -- as the output reports them, where it does. */
  private clockPair(): { ctx: number; perf: number } {
    const c = this.ctx as AudioContext & { getOutputTimestamp?: () => AudioTimestamp };
    const ts = c.getOutputTimestamp?.();
    if (ts && ts.contextTime && ts.performanceTime) return { ctx: ts.contextTime, perf: ts.performanceTime };
    return { ctx: this.ctx.currentTime, perf: performance.now() };
  }

  /** While the sound is held up: the beat on the wall clock, from the shared start. */
  private wallBeat(): number {
    return this.wallStart.beat + Math.max(0, Date.now() - this.wallStart.ms) / 1000 / this.secPerBeat;
  }

  getPausedBeat() {
    return this.pausedBeat;
  }

  setPausedBeat(beat: number) {
    this.pausedBeat = Math.max(0, Math.min(this.score.totalBeats, beat));
  }

  /**
   * The beat being heard right now -- what the light on the score follows. The context's clock
   * runs ahead of the loudspeaker by the output latency (a few ms on a laptop, 150 ms and more over
   * Bluetooth), so the light would otherwise hit each note before it sounds.
   */
  getCurrentBeat(): number {
    if(this.canonical){const c=this.previousCanonical && this.sharedServerNow()<this.canonical.server?this.previousCanonical:this.canonical;return positionAt(c.state,this.sharedServerNow(c),c.timing);}
    if (!this.playing) return this.pausedBeat;
    if (this.waiting) return this.wallBeat();
    return this.beatAt(this.heardTime());
  }

  /** The beat whose audio is being handed to the output right now (the scheduler's clock). */
  private scheduledBeat(): number {
    if (!this.playing) return this.pausedBeat;
    if (this.waiting) return this.wallBeat();
    return this.beatAt(this.ctx.currentTime);
  }

  // The picture's clock (see visualBeat): the context's time relative to the page's, and the output
  // delay, both smoothed.
  private visualClock: { offset: number; delay: number; sampledAt: number } | null = null;

  /**
   * The beat being heard at `atMs` on the page's clock (performance.now(); for a frame, its
   * requestAnimationFrame timestamp) -- what the picture shows. Not read straight from
   * ctx.currentTime: on many browsers that advances in steps of an audio buffer (10-20 ms), so the
   * picture would move unevenly from one frame to the next -- a full step, then half of one --
   * which smears moving text. Instead the context's time is tracked against the page's clock: its
   * offset is the highest seen (a reading lags its true value by up to one step, never leads it),
   * easing down slowly so it follows real drift and a stalled audio thread; the output delay is
   * smoothed too. The picture then moves evenly, frame by frame, within a millisecond or two of the
   * sound.
   */
  visualBeat(atMs: number): number {
    if(this.canonical)return this.getCurrentBeat();
    if (!this.playing) return this.pausedBeat;
    if (this.waiting) return this.wallBeat();
    const nowSec = performance.now() / 1000;
    const offset = this.ctx.currentTime - nowSec;
    const delay = this.outputDelay();
    const c = this.visualClock;
    if (!c || Math.abs(offset - c.offset) > 0.05) {
      this.visualClock = { offset, delay, sampledAt: nowSec };
    } else {
      const dt = Math.max(0, nowSec - c.sampledAt);
      c.offset = Math.max(offset, c.offset - dt * 0.01);
      c.delay = Math.abs(delay - c.delay) > 0.02 ? delay : c.delay + (delay - c.delay) * 0.05;
      c.sampledAt = nowSec;
    }
    const v = this.visualClock!;
    return this.beatAt(atMs / 1000 + v.offset - v.delay);
  }

  /**
   * The beat the music is laid out at, at audio-clock `time` (the scheduler's clock, before the
   * output latency) -- for timing what comes in against the music (the voice light). Null while it
   * stands still, waits for the sound, or follows a shared rehearsal.
   */
  beatAtContextTime(time: number): number | null {
    if (!this.playing || this.waiting || this.canonical) return null;
    return this.beatAt(time);
  }

  /** The audio-clock time `beat` of the current playback is laid out at (see beatAtContextTime). */
  contextTimeAtBeat(beat: number): number | null {
    if (!this.playing || this.waiting || this.canonical) return null;
    return this.playStartCtxTime + (beat - this.playStartBeat) * this.secPerBeat;
  }

  /** Seconds per beat at the current tempo. */
  get secondsPerBeat(): number {
    return this.secPerBeat;
  }

  private beatAt(ctxTime: number): number {
    return Math.max(this.playStartBeat, this.playStartBeat + (ctxTime - this.playStartCtxTime) / this.secPerBeat);
  }

  /**
   * How long audio takes from the context's clock to the air, in seconds: the device's reported
   * output latency (where the browser reports none, its processing latency), plus the device's own
   * fine adjustment (setLightOffsetMs).
   */
  outputDelay(): number {
    const c = this.ctx as AudioContext & { outputLatency?: number };
    const out = Number.isFinite(c.outputLatency) && c.outputLatency! > 0 ? c.outputLatency! : Number.isFinite(c.baseLatency) ? c.baseLatency : 0;
    return Math.min(0.6, Math.max(0, out + COMPRESSOR_DELAY_SEC + this.lightOffsetSec));
  }

  private lightOffsetSec = 0;
  /** This device's fine adjustment of light against sound: positive lets the light come later. */
  setLightOffsetMs(ms: number) {
    this.lightOffsetSec = (Number.isFinite(ms) ? ms : 0) / 1000;
  }

  private heardTime(): number {
    return this.ctx.currentTime - this.outputDelay();
  }
}
