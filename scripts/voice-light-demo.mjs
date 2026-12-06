/**
 * The voice light (D54) as it looks: the real player (stubbed API) plays a piece while a recording
 * sung to it stands in for the microphone; screenshots at given beats, and optionally a video.
 *
 *   node scripts/voice-light-demo.mjs SUNG.wav [--part B] [--bpm 80] [--beats 6,15.5,21] [--video]
 *
 * The recording must be sung from the piece's start at --bpm. Output goes to VOICE_EVIDENCE
 * (.review-evidence/voice-light by default), outside Git.
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { chromium } from 'playwright';
import { ownerFixture } from './owner-decisions-fixture.mjs';

const argv = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 ? (argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[i + 1] : '1') : fallback;
};
const sung = argv[0];
const part = opt('part', 'B');
const bpm = Number(opt('bpm', '80'));
const beats = opt('beats', '6,15.5,21').split(',').map(Number);
const video = opt('video', '') === '1';
const score = opt('score', 'public/evening-rise.musicxml');
const out = path.resolve(process.env.VOICE_EVIDENCE ?? '.review-evidence/voice-light');
await fs.mkdir(out, { recursive: true });
const wav = await fs.readFile(sung);
const xml = await fs.readFile(score, 'utf8');

const hooks = `
window.voiceDemo = {
  load: async (xml) => { sessionMode = 'solo'; renderModeControls(); await loadSongLocally({ id: 'voice-demo', title: 'Voice light', xml, format: 'musicxml' }); renderNow(); },
  view: (v) => { setActiveView(v); renderNow(); },
  solo: (name) => { const p = currentScore.parts.find((p) => p.name === name); setPartMixState(p.id, 'solo'); applyMixToViews(); },
  bpm: () => bpm,
  setBpm: (v) => applyBpm(v),
  metronome: (on) => { if (metronomeOn !== on) pushState({ metronomeOn: on }); },
  light: (url, spb) => toggleVoiceLight({ kind: 'recording', url, secPerBeat: spb }),
  play: () => togglePlay(),
  beat: () => engineBeat(),
  playing: () => !!audioEngine?.isPlaying(),
  total: () => currentScore.totalBeats,
};`;

const { server, base } = await ownerFixture(path.join(out, 'fixture'), hooks);
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, args: ['--autoplay-policy=no-user-gesture-required'] });
const results = [];
try {
  const devices = [
    { name: 'laptop', viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, video },
    { name: 'phone', viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, video },
  ];
  for (const d of devices) {
    const context = await browser.newContext({
      viewport: d.viewport, deviceScaleFactor: d.deviceScaleFactor, isMobile: d.isMobile, hasTouch: d.hasTouch, colorScheme: 'dark',
    });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e)));
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
    await page.route('**/voice-demo.wav', (r) => r.fulfill({ body: wav, contentType: 'audio/wav' }));
    await page.goto(base + 'owner.html');
    await page.waitForFunction(() => window.ownerReady, null, { timeout: 60000 });
    await page.evaluate((x) => window.voiceDemo.load(x), xml);
    await page.evaluate(() => window.voiceDemo.view('roll'));
    await page.evaluate((name) => window.voiceDemo.solo(name), part);
    await page.evaluate(() => window.voiceDemo.metronome(false));
    if ((await page.evaluate(() => window.voiceDemo.bpm())) !== bpm) await page.evaluate((v) => window.voiceDemo.setBpm(v), bpm);
    await page.evaluate((spb) => window.voiceDemo.light('/voice-demo.wav', spb), 60 / bpm);
    await page.waitForTimeout(400);
    // The video: the page's own frames (DevTools screencast), with their times, made into an mp4
    // afterwards (ffmpeg) with the sung recording as its sound.
    const frames = [];
    let cdp = null;
    if (d.video) {
      cdp = await context.newCDPSession(page);
      cdp.on('Page.screencastFrame', async ({ data, metadata, sessionId }) => {
        frames.push({ t: metadata.timestamp, data });
        await cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {});
      });
      await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 88, everyNthFrame: 1 });
    }
    const started = Date.now();
    await page.evaluate(() => window.voiceDemo.play());
    let musicAt = null;
    if (d.video) {
      await page.waitForFunction(() => window.voiceDemo.beat() > 0.05, null, { timeout: 30000, polling: 5 });
      const beat = await page.evaluate(() => window.voiceDemo.beat());
      musicAt = Date.now() / 1000 - beat * (60 / bpm);
    }
    for (const b of beats) {
      await page.waitForFunction((b) => window.voiceDemo.beat() >= b || !window.voiceDemo.playing(), b, { timeout: 120000, polling: 16 });
      const file = path.join(out, `${d.name}-beat-${String(b).replace('.', '_')}.png`);
      await page.screenshot({ path: file });
      results.push({ device: d.name, beat: b, file });
    }
    // The end of the run: the music stops and goes back to the start; the trace stays as a line.
    await page.waitForFunction(() => !window.voiceDemo.playing(), null, { timeout: 120000 });
    await page.waitForTimeout(1200);
    const end = path.join(out, `${d.name}-after-run.png`);
    await page.screenshot({ path: end });
    results.push({ device: d.name, beat: 'after run', file: end, seconds: (Date.now() - started) / 1000 });
    if (d.video && frames.length) {
      await cdp.send('Page.stopScreencast');
      const dir = path.join(out, 'frames');
      await fs.rm(dir, { recursive: true, force: true });
      await fs.mkdir(dir, { recursive: true });
      const list = [];
      for (let i = 0; i < frames.length; i++) {
        const file = path.join(dir, `f${String(i).padStart(5, '0')}.jpg`);
        await fs.writeFile(file, Buffer.from(frames[i].data, 'base64'));
        const next = frames[i + 1]?.t ?? frames[i].t + 0.04;
        list.push(`file '${file}'`, `duration ${Math.max(0.001, next - frames[i].t).toFixed(4)}`);
      }
      await fs.writeFile(path.join(dir, 'list.txt'), list.join('\n') + '\n');
      const mp4 = path.join(out, `${d.name}-voice-light.mp4`);
      // The recording starts where the music does: its offset within the video.
      const lead = Math.max(0, musicAt - frames[0].t);
      execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', path.join(dir, 'list.txt'), '-itsoffset', lead.toFixed(3), '-i', path.resolve(sung),
        '-map', '0:v', '-map', '1:a', '-vf', 'fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20', '-c:a', 'aac', '-b:a', '160k', '-shortest', mp4]);
      results.push({ device: d.name, video: mp4, frames: frames.length });
    }
    if (errors.length) results.push({ device: d.name, errors });
    await context.close();
  }
} finally {
  await browser.close();
  await server.close();
}
console.log(JSON.stringify(results, null, 1));
