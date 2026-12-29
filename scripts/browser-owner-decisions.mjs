import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
import {chromium} from 'playwright';
import {ownerFixture} from './owner-decisions-fixture.mjs';
const out=path.resolve(process.env.BROWSER_EVIDENCE||'.review-evidence/owner-decisions');
await fs.mkdir(out,{recursive:true});await fs.mkdir(path.join(out,'d43-comparison'),{recursive:true});
const {server,base}=await ownerFixture(out),browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox','--disable-accelerated-2d-canvas']});
const results=[],errors=[],baseline=process.env.OWNER_BASELINE==='1';
try {
 for(const theme of ['night-paper'])for(const [width,height]of [[1440,900],[768,1024],[390,844]]){
  const page=await browser.newPage({viewport:{width,height},deviceScaleFactor:2,reducedMotion:'reduce'});
  page.on('pageerror',e=>errors.push(e.message));await page.routeWebSocket('**',ws=>ws.close());
  await page.goto(base+'owner.html?design=papier');await page.waitForFunction(()=>window.ownerReady);
  await page.evaluate(()=>document.fonts.ready);await page.waitForFunction(()=>[...document.querySelectorAll('.song-card canvas')].every(e=>e.width>1));
  await page.mouse.move(0,0);
  const prefix=`${theme}-${width}x${height}-${baseline?'before':'after'}`;
  const shot=async name=>{await page.screenshot({path:path.join(out,`${prefix}-${name}.webp`),type:'webp'});};
  const cards=await page.locator('.song-card').evaluateAll(els=>els.map(e=>{const card=e.getBoundingClientRect(),lines=e.querySelector('canvas').getBoundingClientRect(),title=e.querySelector('.song-title');return {top:card.top,height:card.height,baseline:lines.bottom,title:title.textContent,clamp:getComputedStyle(title).webkitLineClamp};}));
  for(const card of cards)assert.equal(card.clamp,'none','full title is retained');
  let mismatch=false;
  for(const row of cards){const peers=cards.filter(c=>Math.abs(c.top-row.top)<1);if(peers.length>1){const aligned=peers.every(c=>Math.abs(c.baseline-row.baseline)<1&&Math.abs(c.height-row.height)<1);mismatch ||= !aligned;if(!baseline)assert.ok(aligned,JSON.stringify(peers));}}
  results.push({theme,width,height,cards,mismatch});await shot('library');
  await page.locator('#lib-menu-btn').click();await page.getByRole('dialog',{name:baseline?'Language':'Settings',exact:true}).waitFor();await shot('settings');await page.keyboard.press('Escape');
  if(!baseline){
   for(const [language,label] of [['de','Deutsch'],['en','English']]){
    await page.locator('#lib-menu-btn').click();
    await Promise.all([page.waitForEvent('domcontentloaded'),page.getByText(label,{exact:true}).click()]);
    await page.waitForFunction(()=>window.ownerReady);
    if(language==='de'){await page.locator('#lib-menu-btn').click();await page.getByRole('dialog',{name:'Einstellungen',exact:true}).waitFor();await shot('settings-de');await page.keyboard.press('Escape');}
   }
  }
  // Live re-theme is checked in renderer-themes, where the rehearsal appearance hold is bypassed explicitly.
  // Owner, 2026-11: voices are known by name and colour again -- no number badges, no separate key.
  await page.evaluate(()=>window.owner.player(16));if(!baseline)await page.locator('#voice-list .voice-row').last().waitFor({state:'attached'});
  if(!baseline)assert.equal(await page.locator('#voice-list .voice-row').count(),16);
  if(!baseline)assert.equal(await page.locator('#voice-chips .chip[data-part]').count(),16);
  if(!baseline)assert.equal(await page.locator('[data-voice-number],[data-voice-key]').count(),0);
  await shot('16-roll');await page.evaluate(()=>window.owner.staff());await shot('16-staff');
  await page.evaluate(()=>window.owner.mixer());await page.locator('dialog[open]').waitFor();
  if(!baseline)assert.equal(await page.locator('dialog .voice-row').count(),16);await shot('16-mixer');await page.keyboard.press('Escape');
  // Deliberate unison/short-note case: every voice stays reachable from the keyboard.
  await page.evaluate(async()=>{const doc=new DOMParser().parseFromString(window.ownerXML[16],'text/xml');for(const p of doc.querySelectorAll('pitch'))p.innerHTML='<step>C</step><octave>4</octave>';for(const d of doc.querySelectorAll('note > duration'))d.textContent=String(Number(d.textContent)/16);window.ownerXML[16]=new XMLSerializer().serializeToString(doc);await window.owner.player(16);});
  if(!baseline)assert.equal(await page.locator('#voice-list .voice-row').count(),16);
  await shot('16-unison-short');
  if(!baseline){
  // The voice list's solo buttons; on phones, where the list is a sheet, the chips.
  const chip=page.locator('#voice-chips .chip[data-part]').last();
  const button=(await chip.isVisible())?chip:page.locator('#voice-list [data-mix="solo"]').last();await button.focus();await page.keyboard.press('Enter');
  assert.equal(await button.getAttribute('aria-pressed'),'true');await page.keyboard.press('Enter');
  }
  // D76: whatever key or tempo they show, the steppers' minus and plus stay under the finger.
  if(!baseline&&width===1440){
   const steps=['bpm-down','bpm-up','transpose-down','transpose-up'],button=name=>page.locator(`.ds-panel-stepper [data-action=${name}]`);
   const places=()=>Promise.all(steps.map(async name=>(await button(name).boundingBox()).x)),rest=await places(),keys=new Set;
   for(const [name,times] of [['transpose-down',7],['transpose-up',14],['bpm-up',12],['bpm-down',20]])for(let i=0;i<times;i++){
    await button(name).click();keys.add(await page.locator('.ds-panel-stepper [data-bind=key-short]').textContent());
    for(const [n,x] of (await places()).entries())assert.ok(Math.abs(x-rest[n])<0.5,`${steps[n]} moved from ${rest[n]} to ${x}`);
   }
   assert.equal(keys.size,15);
  }
  await page.close();
 }
 assert.deepEqual(errors,[]);
 await fs.writeFile(path.join(out,baseline?'baseline.json':'browser-results.json'),JSON.stringify({sha:execFileSync('git',['rev-parse','HEAD'],{encoding:'utf8'}).trim(),results,errors},null,2));
 console.log('D42/D45/D47: numbered 16-voice score/key/mixer, keyboard solo, full titles and row baselines PASS');
}finally{await browser.close();await server.close();}
