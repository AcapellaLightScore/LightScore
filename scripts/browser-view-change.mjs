/**
 * Real player, stubbed API: from the roll to the staves and back (D80, src/viewChange.ts), tapped for
 * real. At every corner of zoom, at a desk and on a phone, standing still and playing: the notes that
 * travel start as their bars and end on their heads (or the other way round), the reading line's light
 * ends where the view has it, and what is left at the end is the plain view, as if there had been no
 * movement. A second tap is there at once; with reduced motion nothing moves; pictures that come too
 * slowly give way to a view that simply appears.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import { chromium } from 'playwright';
import sharp from 'sharp';
import { ownerFixture } from './owner-decisions-fixture.mjs';

const out = path.resolve(process.env.BROWSER_EVIDENCE ?? '.review-evidence/view-change');
await fs.mkdir(out, { recursive: true });
const hooks = `
window.viewCheck = {
  load: async () => { sessionMode = 'solo'; await loadSongLocally({ id: 'view-check', title: 'Evening Rise', xml: window.ownerXML.demo, format: 'musicxml' }); renderNow(); },
  at: (beat) => { seekToBeat(beat); viewGlide = null; viewOffsetBeats = 0; renderNow(); },
  zoom: (roll, staff) => { zoomOf.roll = roll; zoomOf.staff = staff; pianoRoll.setZoom(roll); staffView.setZoom(staff); renderNow(); },
  plain: (view) => { setActiveView(view); renderNow(); },
  stop: () => { audioEngine.pause(); renderNow(); },
  change: () => viewChange,
  views: () => ({ roll: pianoRoll, staff: staffView }),
  beat: () => displayBeat(),
};`;
const { server, base } = await ownerFixture(out, hooks);
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox', '--autoplay-policy=no-user-gesture-required'] });
const demo = await fs.readFile('public/evening-rise.musicxml', 'utf8');
const rest = { change: null, sheet: true, slow: false };

async function open(device, reducedMotion = 'no-preference') {
  const context = await browser.newContext({ ...device, colorScheme: 'dark', reducedMotion });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript(() => { localStorage.setItem('ai-capella-lang', 'en'); localStorage.setItem('ai-capella-intro-off', '1'); });
  await page.routeWebSocket('**', (ws) => ws.close());
  await page.goto(`${base}owner.html`);
  await page.waitForFunction(() => window.ownerReady, null, { timeout: 120_000 });
  await page.evaluate((xml) => { window.ownerXML.demo = xml; }, demo);
  await page.evaluate(() => window.viewCheck.load());
  // (How fast this machine draws is not the question here: only the last case may find it too slow.)
  await page.evaluate(() => { const change = window.viewCheck.change(); Object.defineProperty(change, 'slow', { get: () => window.tooSlow ?? false, set: (v) => { if (window.maySlow) window.tooSlow = v; }, configurable: true }); });
  const tap = (view) => page.locator(`#view-seg [data-view="${view}"]`).click();
  const active = () => page.evaluate(() => window.viewCheck.change().active);
  const over = () => page.waitForFunction(() => !window.viewCheck.change().active, null, { timeout: 10_000 });
  const state = () => page.evaluate(() => ({ change: document.querySelector('#stage').dataset.change ?? null, sheet: document.querySelector('#view-change').hidden, slow: window.tooSlow ?? false }));
  const shown = () => page.evaluate(() => ['roll', 'staff'].filter((id) => !document.getElementById(id).hidden));
  return { context, page, errors, tap, active, over, state, shown };
}

const differs = async (a, b) => {
  const [x, y] = await Promise.all([a, b].map((p) => sharp(p).removeAlpha().raw().toBuffer()));
  let n = 0;
  for (let i = 0; i < x.length; i++) if (Math.abs(x[i] - y[i]) > 24) n++;
  return n / x.length;
};

const cases = [
  ['desk', { viewport: { width: 1280, height: 760 }, deviceScaleFactor: 1 }],
  ['phone', { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }],
];
try {
  await Promise.all(cases.map(async ([name, device]) => {
    const { context, page, errors, tap, active, over, state, shown } = await open(device);
    for (const [roll, staff] of [[1, 1], [0.25, 0.25], [0.25, 3], [3, 0.25], [3, 3]]) {
      await page.evaluate(([r, s]) => { window.viewCheck.plain('roll'); window.viewCheck.zoom(r, s); window.viewCheck.at(22.25); }, [roll, staff]);
      for (const to of ['staff', 'roll']) {
        const what = `${name}, roll ${roll}, staves ${staff}, to ${to}`;
        await tap(to);
        assert.ok(await active(), `${what}: the notes set out`);
        // Every note both views show has a place in both, finite and on their paper's scale.
        const travelling = await page.waitForFunction(() => {
          const run = window.viewCheck.change().run;
          if (!run?.pairs) return !run && { gone: true };
          const beat = window.viewCheck.beat();
          let near = 0;
          for (const { bar, head } of run.pairs) {
            const a = run.roll.placeOf(bar, beat);
            const b = run.staff.placeOf(head, beat);
            if (!a || ![a.x, a.y, a.w, a.h, b.x, b.y, b.w, b.h].every(Number.isFinite) || a.w <= 0 || a.h <= 0) return { broken: true };
            if (a.x + a.w > 0 && a.x < innerWidth && b.x + b.w > 0 && b.x < innerWidth) near++;
          }
          return { pairs: run.pairs.length, near };
        }, null, { timeout: 5_000 }).then((h) => h.jsonValue());
        assert.ok(travelling.pairs > 100 && travelling.near > 0, `${what}: every note finds its other place (${JSON.stringify(travelling)})`);
        await over();
        assert.deepEqual(await state(), rest, `${what}: nothing of the movement is left`);
        assert.deepEqual(await shown(), [to], `${what}: the one view is shown`);
        await page.mouse.move(2, 2);
        await page.waitForTimeout(250);
        const after = path.join(out, `${name}-${roll}-${staff}-${to}.png`);
        await page.locator('#stage').screenshot({ path: after });
        // The same view, come to without the movement.
        const plain = path.join(out, `${name}-${roll}-${staff}-${to}-plain.png`);
        await page.evaluate((v) => { window.viewCheck.plain(v === 'roll' ? 'staff' : 'roll'); window.viewCheck.plain(v); window.viewCheck.at(22.25); }, to);
        await page.waitForTimeout(250);
        await page.locator('#stage').screenshot({ path: plain });
        const d = await differs(after, plain);
        assert.ok(d < 0.004, `${what}: it ends as the plain view (${(d * 100).toFixed(2)} % differ)`);
      }
    }

    // A second tap while they travel: there at once.
    await page.evaluate(() => { window.viewCheck.zoom(1, 1); window.viewCheck.at(22.25); });
    const at = await page.evaluate(() => { const button = (v) => document.querySelector(`#view-seg [data-view="${v}"]`); button('staff').click(); const going = window.viewCheck.change().active; button('roll').click(); return [going, window.viewCheck.change().active]; });
    assert.deepEqual(at, [true, false], `${name}: a second tap is there at once`);
    assert.deepEqual([await state(), await shown()], [rest, ['roll']], `${name}: and leaves nothing behind`);

    // While the music plays, and with the zoom changed on the way.
    await page.locator('[data-action=play]').first().click();
    await page.waitForTimeout(600);
    await tap('staff');
    await page.evaluate(() => window.viewCheck.zoom(0.5, 2));
    await over();
    assert.deepEqual([await state(), await shown()], [rest, ['staff']], `${name}: also while playing, zoomed on the way`);
    await page.evaluate(() => window.viewCheck.stop());

    // Where pictures come too slowly, the view appears instead -- now and from then on.
    await page.evaluate(() => { window.maySlow = true; const v = window.viewCheck.change(); const frame = v.frame.bind(v); v.frame = (...a) => { const until = performance.now() + 110; while (performance.now() < until); return frame(...a); }; });
    await tap('roll');
    await over();
    await page.waitForFunction(() => window.tooSlow, null, { timeout: 5_000 });
    await tap('staff');
    assert.equal(await active(), false, `${name}: too slow: nothing travels any more`);
    assert.deepEqual([(await state()).change, await shown()], ['appear', ['staff']], `${name}: the view appears`);
    assert.deepEqual(errors, [], `${name}: no errors`);
    await context.close();
    console.log(`VIEW_CHANGE ${name} PASS`);
  }));

  const { context, tap, active, state, shown, errors } = await open(cases[0][1], 'reduce');
  await tap('staff');
  assert.equal(await active(), false, 'reduced motion: nothing moves');
  assert.deepEqual([await state(), await shown(), errors], [rest, ['staff'], []], 'reduced motion: the view is there');
  await context.close();
  console.log('VIEW_CHANGE reduced motion PASS');
} finally {
  await browser.close();
  await server.close();
}
process.exit(0);
