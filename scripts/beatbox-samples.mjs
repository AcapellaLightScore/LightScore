#!/usr/bin/env node
// Cuts beatbox recordings into single hits for the sung playback (src/beatbox.ts).
//
//   node scripts/beatbox-samples.mjs <folder with the recordings> [--out public/samples/beatbox]
//
// One recording per sound, named after it (kick.wav, snare.m4a, hihat.mp3 ... any format ffmpeg
// reads; German names as in ALIASES work too), each a few takes of that one sound with a pause
// between. Every take becomes one hit: cut from just before its attack to where it has died away,
// faded at both ends, its peak set to -1 dBFS, and written as <sound>-<n>.wav (WAV: an MP3 would
// put the encoder's padding in front of the attack, and a hit has to land on the beat). Takes far
// quieter or louder than the others of that sound are left out. Writes manifest.json, which the app
// reads. Needs ffmpeg.

import { execFileSync } from 'node:child_process';
import { mkdirSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { basename, extname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const SOUNDS = ['kick', 'snare', 'clap', 'hihat', 'openhat', 'crash', 'tomlow', 'tomhigh'];
const ALIASES = {
  bassdrum: 'kick', bass: 'kick', bd: 'kick', stampfen: 'kick',
  sd: 'snare', klatschen: 'clap', klatsch: 'clap',
  hh: 'hihat', 'hi-hat': 'hihat', closedhat: 'hihat', schnipsen: 'hihat',
  'open-hat': 'openhat', ride: 'openhat', becken: 'crash',
  'tom-low': 'tomlow', 'tom-tief': 'tomlow', tomtief: 'tomlow',
  'tom-high': 'tomhigh', 'tom-hoch': 'tomhigh', tomhoch: 'tomhigh', tom: 'tomhigh',
};
export const RATE = 44100;
const HOP = Math.round(RATE * 0.005); // 5 ms frames
const PREROLL = Math.round(RATE * 0.002);
const FADE_IN = Math.round(RATE * 0.002);
const FADE_OUT = Math.round(RATE * 0.03);
const MAX_SEC = { crash: 2, openhat: 1.2 };

/** The sound a recording's file name names, or null. */
export function soundOf(file) {
  const name = basename(file, extname(file)).toLowerCase().replace(/[\s_]+/g, '-').replace(/-?\d+$/, '');
  if (SOUNDS.includes(name)) return name;
  return ALIASES[name] ?? ALIASES[name.replace(/-/g, '')] ?? null;
}

function frameLevels(samples) {
  const levels = new Float32Array(Math.floor(samples.length / HOP));
  for (let f = 0; f < levels.length; f++) {
    let sum = 0;
    for (let i = f * HOP; i < (f + 1) * HOP; i++) sum += samples[i] * samples[i];
    levels[f] = Math.sqrt(sum / HOP);
  }
  return levels;
}

/**
 * The takes in one recording, as [start, end) sample ranges: a take starts where the level jumps
 * well above the room's noise and ends once it has stayed near the noise (or 1/50 of the take's
 * own peak) for 60 ms.
 */
export function findHits(samples, sound = 'snare') {
  const levels = frameLevels(samples);
  if (!levels.length) return [];
  const sorted = Float32Array.from(levels).sort();
  const floor = Math.max(sorted[Math.floor(sorted.length * 0.1)], 1e-5);
  const loudest = sorted[sorted.length - 1];
  const on = Math.max(floor * 6, loudest * 0.06);
  const maxFrames = Math.round(((MAX_SEC[sound] ?? 0.8) * RATE) / HOP);
  const quietFrames = 12;
  const hits = [];
  let f = 0;
  while (f < levels.length) {
    if (levels[f] < on) {
      f++;
      continue;
    }
    // The attack: back to where it starts rising from the noise.
    let start = f;
    while (start > 0 && levels[start - 1] > floor * 2 && f - start < 6) start--;
    let peak = 0;
    let end = f;
    let quiet = 0;
    let done = false;
    for (; end < levels.length && end - start < maxFrames; end++) {
      peak = Math.max(peak, levels[end]);
      const off = Math.max(floor * 2, peak / 50);
      quiet = levels[end] < off ? quiet + 1 : 0;
      if (quiet >= quietFrames) {
        end -= quietFrames - 2;
        done = true;
        break;
      }
    }
    const from = Math.max(0, start * HOP - PREROLL);
    const to = Math.min(samples.length, end * HOP);
    // A take the recording stops in the middle of is left out.
    const cut = !done && end >= levels.length;
    if (!cut && to - from >= RATE * 0.03) hits.push({ start: from, end: to, peak });
    f = Math.max(end, f + 1) + quietFrames; // the next take starts after a pause
  }
  return hits;
}

/** Leaves out takes 8 dB quieter or louder than the median take (a cough, a bump, a half-hearted try). */
export function steadyHits(hits) {
  if (hits.length < 3) return hits;
  const peaks = hits.map((h) => h.peak).sort((a, b) => a - b);
  const median = peaks[hits.length >> 1];
  return hits.filter((h) => Math.abs(20 * Math.log10(h.peak / median)) <= 8);
}

/** One take, cut, faded in and out, its peak at -1 dBFS. */
export function shape(samples, { start, end }) {
  const out = Float32Array.from(samples.subarray(start, end));
  let peak = 0;
  for (const v of out) peak = Math.max(peak, Math.abs(v));
  const scale = peak > 0 ? 0.891 / peak : 1;
  for (let i = 0; i < out.length; i++) {
    let g = scale;
    if (i < FADE_IN) g *= i / FADE_IN;
    const left = out.length - 1 - i;
    if (left < FADE_OUT) g *= left / FADE_OUT;
    out[i] *= g;
  }
  return out;
}

/** 16-bit mono WAV. */
export function wav(samples) {
  const buf = Buffer.alloc(44 + samples.length * 2);
  buf.write('RIFF', 0);
  buf.writeUInt32LE(36 + samples.length * 2, 4);
  buf.write('WAVEfmt ', 8);
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20);
  buf.writeUInt16LE(1, 22);
  buf.writeUInt32LE(RATE, 24);
  buf.writeUInt32LE(RATE * 2, 28);
  buf.writeUInt16LE(2, 32);
  buf.writeUInt16LE(16, 34);
  buf.write('data', 36);
  buf.writeUInt32LE(samples.length * 2, 40);
  for (let i = 0; i < samples.length; i++) buf.writeInt16LE(Math.round(Math.max(-1, Math.min(1, samples[i])) * 32767), 44 + i * 2);
  return buf;
}

function decode(file) {
  // Mono, 44.1 kHz, without rumble below 40 Hz (handling noise, the mic stand).
  const raw = execFileSync('ffmpeg', ['-v', 'error', '-i', file, '-ac', '1', '-ar', String(RATE), '-af', 'highpass=f=40', '-f', 'f32le', '-'], {
    maxBuffer: 1 << 30,
  });
  return new Float32Array(raw.buffer, raw.byteOffset, raw.length / 4);
}

function main(argv) {
  const args = argv.slice(2);
  const outAt = args.indexOf('--out');
  const out = outAt >= 0 ? args.splice(outAt, 2)[1] : 'public/samples/beatbox';
  const maxAt = args.indexOf('--max');
  const max = maxAt >= 0 ? Number(args.splice(maxAt, 2)[1]) : 6;
  const [folder] = args;
  if (!folder) {
    console.error('usage: node scripts/beatbox-samples.mjs <folder with the recordings> [--out DIR] [--max N]');
    process.exit(2);
  }
  const files = readdirSync(folder).filter((f) => !f.startsWith('.'));
  const manifest = { sounds: {} };
  mkdirSync(out, { recursive: true });
  for (const old of readdirSync(out)) if (/\.wav$/.test(old)) rmSync(join(out, old));
  for (const file of files.sort()) {
    const sound = soundOf(file);
    if (!sound) {
      console.warn(`  ${file}: not a sound I know (${SOUNDS.join(', ')}), skipped`);
      continue;
    }
    const samples = decode(join(folder, file));
    const found = findHits(samples, sound);
    const hits = steadyHits(found).slice(0, max);
    const list = (manifest.sounds[sound] ??= []);
    for (const hit of hits) {
      const name = `${sound}-${list.length + 1}.wav`;
      writeFileSync(join(out, name), wav(shape(samples, hit)));
      list.push(name);
    }
    const lengths = hits.map((h) => Math.round(((h.end - h.start) / RATE) * 1000));
    console.log(`  ${file} -> ${sound}: ${found.length} takes found, ${hits.length} kept (${lengths.join(', ')} ms)`);
    if (hits.length < 3) console.warn(`  ${sound}: only ${hits.length} -- more takes, with a clear pause between, would sound less mechanical`);
  }
  for (const sound of SOUNDS) if (!manifest.sounds[sound]) console.log(`  ${sound}: not recorded (a near sound stands in, see src/beatbox.ts)`);
  writeFileSync(join(out, 'manifest.json'), JSON.stringify(manifest, null, 2) + '\n');
  console.log(`Wrote ${join(out, 'manifest.json')}`);
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) main(process.argv);
