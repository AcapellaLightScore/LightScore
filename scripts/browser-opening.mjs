// A booklet opens into the player and closes again (D68), on a wide and an upright screen; a piece that
// cannot be read closes again; from the index and with reduced motion nothing moves.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {chromium} from 'playwright';
import {ownerFixture} from './owner-decisions-fixture.mjs';
const out=path.resolve(process.env.BROWSER_EVIDENCE||'.review-evidence/opening');await fs.mkdir(out,{recursive:true});
const {server,base}=await ownerFixture(out),browser=await chromium.launch({headless:true,args:['--no-sandbox']});
try{
 await Promise.all([['wide',1440,900,false],['upright',390,844,true]].flatMap(([name,width,height,hasTouch])=>['booklets','list'].map(async view=>{
  const context=await browser.newContext({viewport:{width,height},hasTouch,reducedMotion:'no-preference'}),page=await context.newPage(),errors=[];
  page.on('pageerror',e=>errors.push(e.message));await page.routeWebSocket('**',ws=>ws.close());
  await page.addInitScript(view=>{localStorage.setItem('ai-capella-intro-off','1');localStorage.setItem('lightscore-library-view',view);},view);
  await page.goto(base+'owner.html');await page.waitForFunction(()=>window.ownerReady);
  await page.waitForFunction(()=>[...document.querySelectorAll('.song-card canvas')].slice(0,2).every(c=>c.width>1));
  await page.evaluate(()=>{window.seen=[];new MutationObserver(records=>{for(const r of records){for(const n of r.addedNodes)if(n.classList?.contains('ds-library-opening'))seen.push(n.classList.contains('is-closing')?'closes':'opens');for(const n of r.removedNodes)if(n.classList?.contains('ds-library-opening'))seen.push('gone');}}).observe(document.querySelector('#app'),{childList:true});});
  const mode=()=>page.evaluate(()=>document.querySelector('#app').className.match(/mode-(\w+)/)[1]);
  const settled=n=>page.waitForFunction(n=>seen.filter(s=>s==='gone').length===n,n);
  const clean=async()=>{assert.equal(await page.locator('.is-staying,.is-turning').count(),0,'Only one screen is left');assert.deepEqual(await page.locator('#player').evaluate(e=>[e.getAttribute('style')||'',e.getAnimations().length]),['',0],'The player stands still, whole and in its place');assert.equal(await page.locator('.song-card').evaluateAll(cards=>cards.filter(c=>c.style.visibility).length),0,'Every booklet lies in its place');};
  const title=await page.locator('.song-card .song-title').first().innerText();
  if(view==='list'){
   // The index is a list, not a book: a piece simply comes, and goes.
   await page.locator('.song-open').first().click();await page.locator('#player').waitFor();assert.equal(await page.locator('#song-title').innerText(),title);assert.ok(await page.locator('#library').isHidden());await clean();
   await page.locator('#library-back-btn').click();await page.locator('#library').waitFor();assert.ok(await page.locator('#player').isHidden());await clean();
   assert.deepEqual(await page.evaluate(()=>seen),[]);assert.deepEqual(errors,[]);console.log('OPENING',name,view,'PASS');await context.close();return;
  }
  await page.locator('.song-open').first().click();
  // What lies behind the cover is the player itself: its left half on the inside of the cover, or all of it.
  const pages=await page.waitForFunction(()=>{const p=document.querySelector('#player.is-turning');return p&&{playing:document.querySelector('#app').className.includes('mode-player'),left:document.querySelectorAll('.ds-library-opening #roll').length,cut:p.style.clipPath};}).then(h=>h.jsonValue());
  assert.deepEqual(pages,{playing:true,left:name==='wide'?1:0,cut:name==='wide'?`inset(0px 0px 0px ${width/2}px)`:''});await settled(1);
  assert.equal(await mode(),'player');assert.equal(await page.locator('#song-title').innerText(),title);assert.ok(await page.locator('#library').isHidden());await clean();
  await page.locator('#library-back-btn').click();await settled(2);
  assert.equal(await mode(),'library');assert.ok(await page.locator('#player').isHidden());await clean();
  // Again, from a piece that is still open.
  await page.locator('.song-open').first().click();await settled(3);assert.equal(await mode(),'player');await page.locator('#library-back-btn').click();await settled(4);
  assert.deepEqual(await page.evaluate(()=>seen),['opens','gone','closes','gone','opens','gone','closes','gone']);
  // A piece that cannot be read: the booklet closes, and the repertoire can be used again.
  await page.evaluate(()=>{window.ownerSongs[1].xml='<nothing';});
  await page.locator('.song-open').nth(1).click();await settled(5);assert.equal(await mode(),'library');await clean();
  await page.locator('.song-open').first().click();await settled(6);assert.equal(await mode(),'player');
  await page.locator('#library-back-btn').click();await settled(7);
  await page.emulateMedia({reducedMotion:'reduce'});const before=await page.evaluate(()=>seen.length);
  await page.locator('.song-open').first().click();await page.locator('#player').waitFor();await page.locator('#library-back-btn').click();await page.locator('#library').waitFor();
  assert.equal(await page.evaluate(()=>seen.length),before,'Reduced motion: a plain change');
  assert.deepEqual(errors,[]);console.log('OPENING',name,view,'PASS');await context.close();
 })));
}finally{await browser.close();await server.close();}
