/**
 * The grand piano in the real player, with the API stubbed: a piece plays from its recordings, only those it needs
 * are fetched, another key fetches what is new, a voice on Solo is struck harder where it accompanies, and a score
 * that prints swing swings without being asked (and offers no choice).
 *
 *   node scripts/browser-piano.mjs        (CHROMIUM=/path/to/chromium where Playwright's own is missing)
 */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import { chromium } from 'playwright';
import { ownerFixture } from './owner-decisions-fixture.mjs';

const out = path.resolve(process.env.PIANO_EVIDENCE ?? '.review-evidence/piano');
await fs.mkdir(out, { recursive: true });
const { server, base } = await ownerFixture(out, `
window.pianoHooks = {
  load: async (id, xml) => { sessionMode = 'solo'; await loadSongLocally({ id, title: id, xml, format: 'musicxml' }); setActiveView('roll'); renderNow(); },
  key: (by) => applyTranspose(by),
  toggle: () => togglePlay(),
  solo: (index) => { setPartMixState(currentScore.parts[index].id, 'solo'); applyMixToViews(); },
  settings: () => { document.querySelectorAll('[role=menu]').forEach((m) => m.remove()); openSettingsMenu(document.body); return [...document.querySelectorAll('[role=menu]')].map((m) => m.innerText).join('|'); },
  second: () => playedScore.notes.filter((n) => n.startBeat > 0 && n.startBeat < 1).map((n) => n.startBeat)[0],
  strike: (index) => { const e = audioEngine, id = currentScore.parts[index].id, n = e.score.notes.filter((n) => n.partId === id); return n.map((x) => { const t = e.touchOf(x), v = t.shape + (e.chosen.has(id) ? Math.max(6.5, t.balance) : t.balance); return v; }).reduce((a, b) => a + b, 0) / n.length; },
  state: () => ({ playing: !!audioEngine?.isPlaying(), beat: engineBeat() }),
};`);
const browser = await chromium.launch({ args: ['--no-sandbox', '--autoplay-policy=no-user-gesture-required'], ...(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {}) });
try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  const problems = [];
  const fetched = [];
  page.on('pageerror', (e) => problems.push(e.message));
  page.on('console', (m) => { if (/piano recording|scheduled/.test(m.text())) problems.push(m.text()); });
  page.on('response', (r) => { if (r.url().includes('/samples/piano/')) fetched.push([r.url().split('/piano/')[1], r.status()]); });
  await page.goto(`${base}owner.html`);
  await page.waitForFunction(() => window.ownerReady, null, { timeout: 60_000 });
  const hook = (name, ...a) => page.evaluate(([n, x]) => window.pianoHooks[n](...x), [name, a]);

  await hook('load', 'evening', await fs.readFile('public/evening-rise.musicxml', 'utf8'));
  await page.waitForTimeout(1500);
  const first = fetched.length;
  assert.ok(first > 10 && first <= 48 + 22, `${first} recordings`);
  await hook('toggle');
  await page.waitForTimeout(1500);
  const playing = await hook('state');
  assert.ok(playing.playing && playing.beat > 0.5, JSON.stringify(playing));
  const weakest = (await Promise.all([0, 1, 2, 3].map(async (i) => [i, await hook('strike', i)]))).sort((a, b) => a[1] - b[1])[0];
  await hook('solo', weakest[0]);
  assert.ok((await hook('strike', weakest[0])) > weakest[1] + 3, 'a voice on Solo is played as the leading one');
  await hook('key', 5);
  await page.waitForTimeout(1200);
  assert.ok(fetched.length > first, 'another key needs other recordings');
  assert.ok(fetched.length < first * 2 + 10, 'only the new ones');
  assert.deepEqual(fetched.filter(([, status]) => status !== 200), []);
  assert.equal(new Set(fetched.map(([f]) => f)).size, fetched.length, 'each fetched once');
  await hook('toggle');

  const swing = (words) => `<score-partwise><part-list><score-part id="P1"><part-name>Tenor</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>2</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>${words}${'<note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note>'.repeat(8)}</measure></part></score-partwise>`;
  await hook('load', 'straight', swing(''));
  assert.equal(await hook('second'), 0.5);
  assert.match(await hook('settings'), /Swing \(/);
  await hook('load', 'swung', swing('<direction><direction-type><words>Medium swing</words></direction-type></direction>'));
  assert.ok(Math.abs((await hook('second')) - 2 / 3) < 1e-6);
  assert.doesNotMatch(await hook('settings'), /Swing \(/);
  assert.deepEqual(problems, []);
  console.log(`Piano: ${first} recordings for the piece, ${fetched.length} in all; playing, Solo, another key and printed swing as they should be.`);
} finally {
  await browser.close();
  await server.close();
}
