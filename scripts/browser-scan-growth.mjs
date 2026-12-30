/** A scan's card from reading to firm (D88), with a stubbed service: what it says, and the moment of taking it over. */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import { chromium } from 'playwright';
import { ownerFixture } from './owner-decisions-fixture.mjs';

const evidence = process.env.SCAN_EVIDENCE || '.review-evidence/scan-growth';
await fs.mkdir(evidence, { recursive: true });
const { server, base, xml8 } = await ownerFixture(evidence);
const browser = await chromium.launch(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM, args: ['--no-sandbox'] } : {});
let failed = false;
try {
  for (const [name, viewport, reducedMotion] of [['desktop', { width: 1280, height: 800 }, 'no-preference'], ['phone', { width: 390, height: 844 }, 'no-preference'], ['still', { width: 390, height: 844 }, 'reduce']]) {
    const page = await browser.newPage({ viewport, reducedMotion });
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    const pages = (state) => [0, 1].map((i) => ({ page_number: i, source_page: i + 1, state, object_id: 'o', content_type: 'image/png', original_filename: 'Abendlied.pdf' }));
    let job = { id: 'scan-1', state: 'running', stage: 'running', read: 0.25, options: { title: 'Abendlied' }, pages: pages('running') };
    let refuse = true, imports = 0;
    await page.route('**/api/ensembles', (r) => r.fulfill({ json: [{ id: 'fixture', name: 'Choir', kind: 'choir', isLead: true, membershipId: 'lead', capabilities: { editPieces: true, manageMembers: true, transcribe: true } }] }));
    await page.route('**/transcriptions', (r) => r.fulfill({ json: { items: [job], nextCursor: null } }));
    await page.route('**/transcriptions/scan-1/result', (r) => r.fulfill({ contentType: 'application/xml', body: xml8 }));
    await page.route('**/transcriptions/scan-1/import', async (r) => {
      imports++;
      if (refuse) return r.fulfill({ status: 500, json: { error: 'internal_error' } });
      job = { ...job, imported_piece_id: 'piece-1' };
      await r.fulfill({ json: { id: 'piece-1' } });
    });
    await page.goto(base + 'owner.html');
    await page.waitForFunction(() => window.ownerReady, null, { timeout: 60000 });
    const card = page.locator('[data-job="scan-1"]');
    const again = () => page.evaluate(() => window.dispatchEvent(new Event('ensemble:changed')));
    const shot = (step) => card.screenshot({ path: `${evidence}/${name}-${step}.png` });
    await again();
    await card.waitFor({ timeout: 10000 });
    await page.waitForTimeout(1200);
    await shot('1-reading');
    assert.match(await card.innerText(), /Reading all 2 pages/);
    job = { ...job, read: 1 };
    await again();
    await page.waitForFunction(() => /Validating/.test(document.querySelector('[data-job]')?.innerText ?? ''));
    await page.waitForTimeout(1500);
    await shot('2-drawing');
    job = { ...job, state: 'completed', stage: 'completed', pages: pages('completed') };
    await again();
    const use = card.getByRole('button', { name: 'Add to repertoire' });
    await use.waitFor();
    await page.waitForTimeout(4500);
    await shot('3-ready');
    // It could not be taken over: nothing becomes firm, and it can be tried again.
    await use.click();
    await page.waitForFunction(() => !/Read and ready/.test(document.querySelector('[data-job] [role=status]').textContent));
    assert.equal(await use.isEnabled(), true, 'can be tried again');
    refuse = false;
    const start = Date.now();
    await use.click();
    if (reducedMotion === 'no-preference') {
      await page.waitForTimeout(950);
      assert.equal(await card.isVisible(), true, 'the card stays while it becomes firm');
      await shot('4-firm');
    }
    await page.waitForFunction(() => document.querySelector('#app').classList.contains('mode-player'), null, { timeout: 15000 });
    const took = Date.now() - start;
    assert.equal(imports, 2);
    assert.deepEqual(errors, []);
    console.log(`${name}: ok, open after ${took} ms`);
    await page.close();
  }
} catch (error) {
  failed = true;
  console.error(error);
} finally {
  await browser.close();
  await server.close();
}
process.exit(failed ? 1 : 0);
