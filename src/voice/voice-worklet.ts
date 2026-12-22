/**
 * The audio-thread half of the voice light: reads the microphone (or a demo recording) as it
 * arrives and posts the pitch every 5 ms to the page (voiceLight.ts). Running here, the detector
 * never waits for a busy main thread, and the page only receives a few small numbers per frame.
 */
import { PitchDetector, type PitchReading } from './pitch';

declare const sampleRate: number;
declare const currentTime: number;
declare class AudioWorkletProcessor {
  readonly port: MessagePort;
}
declare function registerProcessor(name: string, processor: new () => AudioWorkletProcessor): void;

class VoicePitchProcessor extends AudioWorkletProcessor {
  private detector = new PitchDetector(sampleRate);
  private batch: PitchReading[] = [];
  private flushed = 0;

  constructor() {
    super();
    this.port.postMessage({ type: 'ready', delay: this.detector.delay, rate: this.detector.rate });
  }

  process(inputs: Float32Array[][]): boolean {
    const channel = inputs[0]?.[0];
    if (channel) this.detector.push(channel, currentTime, (r) => this.batch.push(r));
    // About one message per display frame: the readings in it are timed, so nothing is lost.
    if (this.batch.length && currentTime - this.flushed >= 0.012) {
      this.port.postMessage({ type: 'readings', readings: this.batch });
      this.batch = [];
      this.flushed = currentTime;
    }
    return true;
  }
}

registerProcessor('voice-pitch', VoicePitchProcessor);
