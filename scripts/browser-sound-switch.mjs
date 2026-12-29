/**
 * Piano | singing by the voices, on a phone and a desktop, with the render service stubbed: choosing
 * singing starts it at once, without a prompt; any change of tempo or key goes back to the piano and
 * stays there, starting nothing; that and choosing the piano end the rendering no longer wanted.
 *
 *   node scripts/browser-sound-switch.mjs        (screenshots: SOUND_EVIDENCE=/path)
 */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import { chromium } from 'playwright';
import { ownerFixture } from './owner-decisions-fixture.mjs';

const out = path.resolve(process.env.SOUND_EVIDENCE ?? '.review-evidence/sound-switch');
await fs.mkdir(out, { recursive: true });
const { server, base } = await ownerFixture(out, `
window.soundHooks = {
  load: async (xml) => { sessionMode = 'solo'; await loadSongLocally({ id: 'sound', title: 'Sound', xml, format: 'musicxml' }); setActiveView('roll'); renderNow(); },
  key: (by) => applyTranspose(by),
  mode: (m) => { sessionMode = m; renderModeControls(); updateSinging(); },
  toggle: () => togglePlay(),
  settings: () => openSettingsMenu(document.body),
  state: () => ({ sound: playbackSound, playing: !!audioEngine?.isPlaying(), status: singing.entry(currentSinging()?.key)?.status }),
};`);
const xml = await fs.readFile('public/evening-rise.musicxml', 'utf8');
/** A second of silence. */
const wav = (() => {
  const n = 44100, d = Buffer.alloc(44 + n * 2);
  d.write('RIFF', 0); d.writeUInt32LE(36 + n * 2, 4); d.write('WAVEfmt ', 8); d.writeUInt32LE(16, 16); d.writeUInt16LE(1, 20); d.writeUInt16LE(1, 22);
  d.writeUInt32LE(44100, 24); d.writeUInt32LE(88200, 28); d.writeUInt16LE(2, 32); d.writeUInt16LE(16, 34); d.write('data', 36); d.writeUInt32LE(n * 2, 40);
  return d;
})();

const browser = await chromium.launch({ args: ['--no-sandbox', '--autoplay-policy=no-user-gesture-required'], ...(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {}) });
async function run(name, width, height, phone) {
  const page = await browser.newPage({ viewport: { width, height }, hasTouch: phone, isMobile: phone });
  const errors = [], sung = [], expressive = [], stopped = [], jobs = new Map();
  let looks = 0, finish = false;
  page.on('pageerror', (e) => errors.push(e.message));
  await page.route('http://127.0.0.1:8765/**', async (route) => {
    const request = route.request(), url = new URL(request.url()).pathname, method = request.method();
    const headers = { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*' };
    const json = (body) => route.fulfill({ headers, contentType: 'application/json', body: JSON.stringify(body) });
    if (method === 'OPTIONS') return json({});
    if (url === '/v1/health') return json({ ok: true });
    if (url.endsWith('.wav')) return route.fulfill({ headers, contentType: 'audio/wav', body: wav });
    if (url === '/v1/jobs' && method === 'GET') return json([]);
    if (url === '/v1/jobs') {
      const { transpose, dryRun, timeline } = JSON.parse(request.postData());
      if (dryRun) { looks++; return json({ estimateSec: 170, cached: !!jobs.get(transpose)?.done, active: null }); }
      sung.push(transpose);
      expressive.push(timeline.parts.every((p) => p.notes.every((n) => 'sing' in n)));
      const job = jobs.get(transpose) ?? { id: (jobs.size + 10).toString(16), transpose };
      jobs.set(transpose, job);
      return json({ id: job.id });
    }
    const job = [...jobs.values()].find((j) => url.startsWith(`/v1/jobs/${j.id}`));
    if (method === 'DELETE') { stopped.push(job.transpose); return json({}); }
    if (url.endsWith('/listen')) return json({});
    if (finish) job.done = true;
    return json({ state: job.done ? 'done' : 'running', progress: job.done ? 1 : 0.4, offsetSec: 0.4, parts: { P1: { name: 'S', state: job.done ? 'done' : 'running', url: '/a.wav', segments: [{ start: 0, url: '/s.wav' }] } } });
  });
  await page.addInitScript(() => localStorage.setItem('ai-capella-lang', 'en'));
  await page.goto(`${base}owner.html`);
  await page.waitForFunction(() => window.ownerReady, null, { timeout: 60_000 });
  await page.evaluate((x) => window.soundHooks.load(x), xml);
  const on = (selector) => page.locator(selector).filter({ visible: true }).first();
  const state = () => page.evaluate(() => window.soundHooks.state());
  const sounds = async (sound) => {
    await page.waitForFunction((s) => window.soundHooks.state().sound === s, sound, { timeout: 8000 });
    assert.equal(await on('[data-sound][aria-pressed="true"]').getAttribute('data-sound'), sound, `${name}: the switch shows what plays`);
  };
  const key = async (by, times = 1) => { for (let i = 0; i < times; i++) { await page.evaluate((d) => window.soundHooks.key(d), by); await page.waitForTimeout(80); } };
  const is = (status) => page.waitForFunction((x) => window.soundHooks.state().status === x, status, { timeout: 8000 });
  const sing = () => on('[data-sound="sung"]').click();

  await sounds('piano');
  await sing();
  await sounds('sung');
  assert.equal(await page.getByRole('dialog').filter({ visible: true }).count(), 0, `${name}: nothing is asked`);
  await page.evaluate(() => window.soundHooks.toggle());
  await is('rendering');
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(out, `${name}-singing.png`) });
  finish = true;
  await is('ready');

  // The slide pulled by hand: halfway it stays, and both sound; a click only ever leads to one of the two.
  const slide = async (to) => {
    const thumb = await on('[data-sound-switch] .tray-thumb').boundingBox(), tray = await on('[data-sound-switch]').boundingBox();
    const y = thumb.y + thumb.height / 2, x = thumb.x + thumb.width / 2;
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(tray.x + tray.width * to, y, { steps: 6 });
    await page.mouse.up();
  };
  const plays = (sound) => page.waitForFunction((s) => window.soundHooks.state().sound === s, sound, { timeout: 8000 });
  await slide(0.5);
  await plays('both');
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(out, `${name}-both.png`) });
  assert.equal(await on('[data-sound-switch]').locator('[aria-pressed="true"]').count(), 2, `${name}: both are lit`);
  await on('[data-sound="piano"]').click({ position: { x: 6, y: 10 } });
  await sounds('piano');
  await page.waitForTimeout(400);
  await slide(1);
  await sounds('sung');
  await page.waitForTimeout(400);
  await slide(0.1);
  await sounds('piano');
  await page.waitForTimeout(400);
  await sing();
  await sounds('sung');

  // Together across devices the piano plays, without the switch; alone again, it sings again.
  await page.evaluate(() => window.soundHooks.mode('ensemble'));
  assert.equal((await state()).sound, 'piano', `${name}: rehearsals play the piano`);
  assert.equal(await page.locator('[data-sound-switch]').filter({ visible: true }).count(), 0, `${name}: no switch in a rehearsal`);
  await page.evaluate(() => window.soundHooks.mode('solo'));
  await sounds('sung');

  // Without expression, and with it again: another singing, at once (the settings say which); the switch stays where it is.
  const expression = async () => {
    await page.evaluate(() => window.soundHooks.settings());
    await page.getByText('Sing with expression').filter({ visible: true }).first().click();
  };
  assert.deepEqual(expressive, [true], `${name}: sung with expression`);
  await expression();
  await sounds('sung');
  await page.waitForTimeout(300);
  assert.deepEqual(expressive, [true, false], `${name}: and without, once chosen`);
  await expression();
  await sounds('sung');
  assert.deepEqual(expressive, [true, false], `${name}: what is there is not sung again`);
  sung.length = 1;

  // Another key: the piano plays on, silently for the service, and stays, back in the first key too.
  const before = looks;
  await key(1, 4);
  await sounds('piano');
  await key(-1, 4);
  await page.waitForTimeout(900);
  await sounds('piano');
  assert.deepEqual([sung, looks - before], [[0], 0], `${name}: a change asks the service for nothing`);
  assert.equal((await state()).playing, true, `${name}: the music plays on`);
  await sing();
  await sounds('sung');
  assert.deepEqual(sung, [0], `${name}: sung before, not made again`);

  // Changed while it is being sung: that rendering is stopped.
  finish = false;
  await key(2);
  await sounds('piano');
  await sing();
  await is('rendering');
  await page.waitForTimeout(300);
  await key(1);
  await sounds('piano');
  await page.waitForTimeout(200);
  assert.deepEqual([sung, stopped], [[0, 2], [2]], `${name}: what is no longer wanted is stopped`);

  // So does going back to the piano.
  await sing();
  await is('rendering');
  await page.waitForTimeout(300);
  await on('[data-sound="piano"]').click();
  await sounds('piano');
  await page.waitForTimeout(200);
  assert.deepEqual([sung, stopped], [[0, 2, 3], [2, 3]], `${name}: the piano stops the singing being made`);

  // Opened again with the piano on: what was sung before is fetched ahead, so choosing it only switches, asking nothing.
  finish = true;
  for (const j of jobs.values()) j.done = true;
  await page.reload();
  await page.waitForFunction(() => window.ownerReady, null, { timeout: 60_000 });
  await page.evaluate((x) => window.soundHooks.load(x), xml);
  await is('ready');
  await sounds('piano');
  const asked = looks + sung.length;
  const took = await page.evaluate(() => {
    const from = performance.now();
    [...document.querySelectorAll('[data-sound="sung"]')].find((b) => b.offsetWidth).click();
    return window.soundHooks.state().sound === 'sung' ? performance.now() - from : -1;
  });
  assert.ok(took >= 0 && took < 100, `${name}: singing made before is there at once (${took} ms)`);
  assert.equal(looks + sung.length, asked, `${name}: without asking`);
  console.log(`${name}: switched in ${took.toFixed(1)} ms`);
  assert.deepEqual(errors, [], `${name}: page errors`);
  await page.close();
  console.log(`${name}: ok`);
}
try {
  await run('phone', 390, 844, true);
  await run('desktop', 1280, 800, false);
} finally {
  await browser.close();
  await server.close();
}
