/**
 * Prepares the grand piano's recordings (src/pianoSamples.ts) from the Salamander Grand Piano V3 (Alexander
 * Holm, CC BY 3.0), as the npm packages @audio-samples/piano-mp3-velocity6/8/10/12/14, -release and -harmonics
 * carry it. Needs ffmpeg.
 *
 *   npm pack @audio-samples/piano-mp3-velocity6 ...   (each unpacked to <folder>/v6, v8 ..., release, harmonics)
 *   node scripts/piano-samples.mjs <folder> [--out public/samples/piano]
 *
 * Per strength (v6 soft ... v14 hard) one stereo recording every third semitone from A1 to C7, its silence cut,
 * shortened with a fade, and all strengths of a note equally loud (as loud as v8 is there): how loud a note
 * sounds is the player's business, the strength only its colour. `off`: what is heard when the key comes back
 * up -- the mechanism and the strings still ringing -- mixed into one short mono recording.
 */
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const from = process.argv[2];
const outAt = process.argv.indexOf('--out');
const out = outAt > 0 ? process.argv[outAt + 1] : 'public/samples/piano';
if (!from) throw new Error('Which folder holds the unpacked packages?');

const RATE = 44100;
const STRENGTHS = [6, 8, 10, 12, 14];
const ROOTS = Array.from({ length: 22 }, (_, i) => 33 + i * 3);
const NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
const nameOf = (midi) => NAMES[midi % 12] + (Math.floor(midi / 12) - 1);
const seconds = (midi) => (midi < 48 ? 6.5 : midi < 60 ? 6 : midi < 72 ? 5.5 : midi < 84 ? 4.5 : 3.5);
const LOUDER = 2.2; // the recordings are quiet; the engine's level counts on this
const OFF_KEY = 0.022, OFF_STRINGS = 0.4375; // what is heard at a note-off, against the notes

/** A package's file, "#" also written "s" (some tools cannot take it in a name). */
function find(folder, name) {
  for (const n of [name, name.replace('#', 's')]) {
    const file = path.join(from, folder, 'package/audio', n);
    if (fs.existsSync(file)) return file;
  }
  return null;
}
function run(args, input) {
  const r = spawnSync('ffmpeg', ['-v', 'error', '-y', ...args], { input, maxBuffer: 1 << 28 });
  if (r.status) throw new Error(String(r.stderr));
  return r.stdout;
}
const read = (file, channels) => {
  const raw = run(['-i', file, '-ac', String(channels), '-ar', String(RATE), '-f', 'f32le', '-']);
  return new Float32Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength));
};
const write = (data, channels, kbit, file) => {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  run(['-f', 'f32le', '-ar', String(RATE), '-ac', String(channels), '-i', '-', '-map_metadata', '-1', '-b:a', `${kbit}k`, file], Buffer.from(data.buffer, data.byteOffset, data.byteLength));
};
/** The frame a recording's attack begins at (2% of its first peak), a few milliseconds early. */
function onset(data, channels) {
  let peak = 0;
  const n = Math.min(data.length, RATE * 0.3 * channels);
  for (let i = 0; i < n; i++) peak = Math.max(peak, Math.abs(data[i]));
  for (let i = 0; i < n; i++) if (Math.abs(data[i]) > peak * 0.02) return Math.max(0, Math.floor(i / channels) - Math.round(RATE * 0.004));
  return 0;
}
function rms(data, at) {
  let sum = 0;
  const n = Math.round(RATE * 0.4) * 2;
  for (let i = at * 2; i < at * 2 + n; i++) sum += data[i] ** 2;
  return Math.sqrt(sum / n);
}

let loudest = 0;
for (const root of ROOTS) {
  const reference = read(find('v8', `${nameOf(root)}v8.mp3`), 2);
  const want = rms(reference, onset(reference, 2));
  for (const strength of STRENGTHS) {
    const data = read(find(`v${strength}`, `${nameOf(root)}v${strength}.mp3`), 2);
    const start = onset(data, 2);
    const gain = (want / rms(data, start)) * LOUDER;
    const frames = Math.min(Math.round(seconds(root) * RATE), data.length / 2 - start);
    const cut = new Float32Array(frames * 2);
    for (let i = 0; i < frames; i++) {
      const left = (frames - i) / (RATE * 1.5);
      const fade = left < 1 ? 0.5 - 0.5 * Math.cos(Math.PI * left) : 1;
      for (const c of [0, 1]) {
        cut[i * 2 + c] = data[(start + i) * 2 + c] * gain * fade;
        loudest = Math.max(loudest, Math.abs(cut[i * 2 + c]));
      }
    }
    write(cut, 2, 112, path.join(out, `v${strength}`, `${root}.mp3`));
  }
  const strings = find('harmonics', `harmL${nameOf(root)}.mp3`);
  const key = read(find('release', `rel${root - 20}.mp3`), 1);
  const ring = strings ? read(strings, 1) : new Float32Array(0);
  const off = new Float32Array(Math.max(key.length, ring.length));
  for (let i = 0; i < off.length; i++) off[i] = ((key[i] ?? 0) * OFF_KEY + (ring[i] ?? 0) * OFF_STRINGS) * 4 * LOUDER;
  write(off, 1, 64, path.join(out, 'off', `${root}.mp3`));
}
console.log(`${ROOTS.length * (STRENGTHS.length + 1)} files in ${out}, highest peak ${loudest.toFixed(2)}`);
