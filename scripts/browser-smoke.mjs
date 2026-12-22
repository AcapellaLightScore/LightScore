const {chromium} = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
import fs from 'node:fs';
import path from 'node:path';
const evidence = process.env.BROWSER_EVIDENCE || path.join(process.cwd(),'.review-evidence','foundation'); fs.mkdirSync(evidence,{recursive:true});
console.log('Evidence:', evidence);
import assert from 'node:assert/strict';
import { checkPlayerThemes } from './browser-themes.mjs';
const mode='start', base=process.env.BROWSER_BASE || 'http://localhost:3000'; fs.mkdirSync(`${evidence}/shots`,{recursive:true});
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined,headless:true,args:['--no-sandbox']});
const context=await browser.newContext({colorScheme:'dark',viewport:{width:1440,height:1000},acceptDownloads:true});
const page=await context.newPage(); const requests=[],errors=[],responses=[],failedRequests=[],consoleErrors=[];
let authPhase='signed-out';
const requestPhases=new WeakMap();
page.on('request',r=>{requests.push(r.url());requestPhases.set(r,authPhase)});
page.on('response',r=>{if(r.status()>=400)responses.push({url:r.url(),status:r.status(),phase:requestPhases.get(r.request())})});
page.on('requestfailed',r=>failedRequests.push({url:r.url(),error:r.failure()?.errorText,phase:requestPhases.get(r)}));
page.on('pageerror',e=>errors.push(e.message));
page.on('console',m=>{if(m.type()==='error')consoleErrors.push({text:m.text(),url:m.location().url})});
await page.addInitScript(()=>{localStorage.setItem('ai-capella-intro-off','1');const A=window.AudioContext; window.__audio=[]; window.AudioContext=class extends A{constructor(...a){super(...a);window.__audio.push(this)}}});
const shot=async n=>page.screenshot({path:`${evidence}/shots/${mode}-${n}.png`,fullPage:true});
const log=(...a)=>console.log(...a);
try{
await page.goto(base+'/?state=__proto__'); await page.getByRole('heading',{name:'Sign in',exact:true}).waitFor();await page.waitForTimeout(2000);await shot('auth-en');
log('STYLE',await page.locator('body').evaluate(el=>({bg:getComputedStyle(el).backgroundColor,color:getComputedStyle(el).color,font:getComputedStyle(el).fontFamily}))); 
await page.getByRole('button',{name:'DE',exact:true}).click(); await page.getByRole('heading',{name:'Anmelden',exact:true}).waitFor();await shot('auth-de');
await page.getByRole('button',{name:'EN',exact:true}).click();await page.locator('nav').getByRole('button',{name:'Create account',exact:true}).click();
const email=`browser-${mode}-${Date.now()}@example.test`,password='Verify-singer-password-42'; fs.writeFileSync(`${evidence}/${mode}-account.json`,JSON.stringify({email,password,base}));
await page.locator('[name=name]').fill('Browser Singer');await page.locator('[name=email]').fill(email);await page.locator('[name=password]').fill(password);await page.locator('form button[type=submit]').click();await page.getByRole('status').filter({hasText:'Check your email'}).waitFor();await shot('signup-mail');
async function mailLink(){const list=await(await fetch(`${process.env.MAILPIT_URL || 'http://127.0.0.1:28025'}/api/v1/messages`)).json();const mail=list.messages.find(m=>m.To.some(t=>t.Address===email));const msg=await(await fetch(`${process.env.MAILPIT_URL || 'http://127.0.0.1:28025'}/api/v1/message/${mail.ID}`)).json();log('MAIL',mail.ID,msg.Subject); return msg.Text.match(/http[^\s]+/)[0];}
await page.goto(await mailLink());await page.locator('[name=password]').fill(password);await page.locator('[name=confirm]').fill(password);await page.locator('form button[type=submit]').click();await page.getByRole('status').filter({hasText:'Email verified'}).waitFor();await shot('verified');await page.getByRole('button',{name:'Sign in',exact:true}).click();
await page.locator('[name=email]').fill(email);await page.locator('[name=password]').fill(password);authPhase='signing-in';await page.locator('form button[type=submit]').click();await page.waitForURL('**/app');authPhase='signed-in';await page.locator('#landing-samples').waitFor({state:'visible'});await page.locator('#landing-samples').click();await page.getByText('Evening Rise',{exact:true}).first().waitFor();await shot('client'); if(await page.getByRole('button',{name:'Skip',exact:true}).isVisible()) await page.getByRole('button',{name:'Skip',exact:true}).click();
await page.getByText('Evening Rise',{exact:true}).first().click();await page.locator('.play-btn').waitFor({state:'visible'});await page.waitForTimeout(2500);if(await page.getByRole('button',{name:'Skip',exact:true}).isVisible())await page.getByRole('button',{name:'Skip',exact:true}).click();await shot('sample'); log('PALETTE', await page.evaluate(()=>({ground:document.documentElement.dataset.theme,ink:getComputedStyle(document.documentElement).getPropertyValue('--ds-surface-sunken'),paper:getComputedStyle(document.documentElement).getPropertyValue('--ds-ink')}))); assert.equal(await page.evaluate(()=>document.documentElement.dataset.theme),'night-paper');
await page.locator('.play-btn').click();await page.waitForTimeout(2000);log('PLAYBACK',await page.evaluate(()=>({audio:window.__audio.map(a=>({state:a.state,time:a.currentTime})),button:document.querySelector('.play-btn').outerHTML,position:document.querySelector('.pos').textContent})));await shot('playing');await page.locator('.play-btn').click();
await page.locator('[data-view=staff]').click();await page.waitForTimeout(3000);log('STAFF',await page.locator('#player svg').count());await shot('staff');
log('MENU-HIT',await page.locator('#player-menu-btn').evaluate(el=>{const r=el.getBoundingClientRect();return {rect:r.toJSON(),hit:document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)?.outerHTML}}));await page.locator('#player-menu-btn').click();await page.getByText('Export as PDF',{exact:true}).click();const download=page.waitForEvent('download',{timeout:60000});await page.getByRole('button',{name:'Create PDF',exact:true}).click();const d=await download;await d.saveAs(`${evidence}/${mode}-export.pdf`);log('PDF',d.suggestedFilename(),fs.statSync(`${evidence}/${mode}-export.pdf`).size);
await page.locator('#player-menu-btn').click(); await page.getByText('Account and devices',{exact:true}).click();
authPhase='signed-out';await page.getByRole('button',{name:'Sign out',exact:true}).click();await page.waitForURL('**/?state=signed-out');await page.goto(base+'/app');log('LOGOUT',page.url());
await page.locator('nav').getByRole('button',{name:'Forgot password',exact:true}).click();await page.locator('[name=email]').fill(email);await page.locator('form button[type=submit]').click();await page.getByRole('status').filter({hasText:'Check your email'}).waitFor();await page.waitForTimeout(500);await page.goto(await mailLink());await page.getByRole('heading',{name:'Reset password',exact:true}).waitFor();assert.equal(new URL(page.url()).search,'');await shot('reset');await page.locator('[name=password]').fill('Reset-singer-password-43');await page.locator('form button[type=submit]').click();await page.getByRole('status').filter({hasText:'Password updated'}).waitFor();await page.getByRole('button',{name:'Sign in',exact:true}).click();await page.locator('[name=email]').fill(email);await page.locator('[name=password]').fill('Reset-singer-password-43');authPhase='signing-in';await page.locator('form button[type=submit]').click();await page.waitForURL('**/app');authPhase='signed-in';await page.getByRole('button',{name:'View samples',exact:true}).click();log('RESET','new password reaches /app');await shot('reset-signed-in'); await page.emulateMedia({colorScheme:'light'}); await page.waitForTimeout(3000); await page.getByText('Evening Rise',{exact:true}).first().click(); await page.locator('.play-btn').waitFor({state:'visible'}); await shot('light-sample'); assert.equal(await page.evaluate(()=>document.documentElement.dataset.theme),'night-paper'); await page.evaluate(()=>localStorage.setItem('ai-capella-design','papier')); await page.reload(); await page.getByText('Evening Rise',{exact:true}).first().click(); await page.locator('.play-btn').waitFor({state:'visible'}); await shot('stored-papier'); assert.equal(await page.evaluate(()=>document.documentElement.dataset.theme),'night-paper');
await checkPlayerThemes(page, base, shot);
}catch(e){log('FAIL',e.stack); await shot('failure');log('BODY',await page.locator('body').innerText());process.exitCode=1;}
finally{
  // Chromium reports generic resource errors. Match each one to an actual response
  // from this origin and a request issued during the explicit signed-out phase.
  const expected=responses.filter(r=>{
    const url=new URL(r.url);
    return r.status===401 && r.phase==='signed-out' && url.origin===new URL(base).origin &&
      ['/api/me','/api/auth/get-session'].includes(url.pathname);
  });
  const unmatched=[...expected];
  for(const entry of consoleErrors){
    const index=unmatched.findIndex(r=>r.url===entry.url);
    if(entry.text==='Failed to load resource: the server responded with a status of 401 (Unauthorized)' && index>=0) unmatched.splice(index,1);
    else errors.push(`${entry.text} (${entry.url || 'unknown URL'})`);
  }
  // Also reject unexpected HTTP errors even if Chromium emits no console message.
  for(const response of responses) if(!expected.includes(response))errors.push(`Unexpected HTTP response ${JSON.stringify(response)}`);
  fs.writeFileSync(`${evidence}/${mode}-requests.json`,JSON.stringify(requests,null,2));
  fs.writeFileSync(`${evidence}/network-errors.json`,JSON.stringify({responses,failedRequests,consoleErrors,expected},null,2));
  log('EXPECTED_SESSION_CHECKS',JSON.stringify(expected));log('ERRORS',JSON.stringify(errors));
  if(errors.length)process.exitCode=1;
  log('FORBIDDEN',requests.filter(u=>/firebase|googleapis|firestore/i.test(new URL(u).hostname)));
  await browser.close();
}
