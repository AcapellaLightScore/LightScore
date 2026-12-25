// The keyboard at the roll's left edge (D70): it stands still while the music runs beneath it, a key goes down
// under the finger and sounds, sliding on plays the next, and nothing there touches the music.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {chromium} from 'playwright';
import {ownerFixture} from './owner-decisions-fixture.mjs';
const out=path.resolve(process.env.BROWSER_EVIDENCE||'.review-evidence/keys');await fs.mkdir(out,{recursive:true});
const hook="window.keysTest={open:()=>audioEngine.previewNote=m=>(window.played??=[]).push(m),beat:()=>displayBeat(),pan:b=>{panByBeats(b);renderNow();},at:(x,y)=>pianoRoll.keyAt(x,y),follow:on=>pianoRoll.setKeysFollow(on),draw:(b,playing)=>pianoRoll.render(b,b,playing,playing),moving:()=>pianoRoll.isAnimating()};";
const {server,base}=await ownerFixture(out,hook),browser=await chromium.launch({headless:true,args:['--no-sandbox']});
try{
 await Promise.all([['wide',1440,900,false],['upright',390,844,true]].map(async([name,width,height,hasTouch])=>{
  const context=await browser.newContext({viewport:{width,height},hasTouch,reducedMotion:'reduce'}),page=await context.newPage(),errors=[];
  page.on('pageerror',e=>errors.push(e.message));await page.routeWebSocket('**',ws=>ws.close());
  await page.addInitScript(()=>localStorage.setItem('ai-capella-intro-off','1'));
  await page.goto(base+'owner.html');await page.waitForFunction(()=>window.ownerReady);
  await page.locator('.song-open').first().click();await page.locator('#player').waitFor();await page.waitForFunction(()=>document.querySelector('#roll-keys').width>1);
  await page.evaluate(()=>keysTest.open());
  const roll=await page.locator('#roll').boundingBox(),drawn=()=>page.locator('#roll-keys').evaluate(c=>c.toDataURL());
  const still=()=>page.waitForFunction(()=>!keysTest.moving());
  await still();const atRest=await drawn();
  // One row a key: under each other the pitches go down by one, and beside a black key lies a white one.
  const rows=await page.evaluate(h=>{const seen=[];for(let y=30;y<h-2;y+=2){const k=keysTest.at(4,y);if(k!==null&&k!==seen.at(-1)?.[0])seen.push([k,y]);}return seen;},roll.height);
  assert.ok(rows.length>8);rows.slice(1).forEach(([k],i)=>assert.equal(k,rows[i][0]-1));
  const black=k=>[1,3,6,8,10].includes((k%12+12)%12),i=rows.findIndex(([k],i)=>i>2&&black(k)),[sharp,y]=rows[i],middle=y+(rows[i+1][1]-y)/2;
  assert.equal(await page.evaluate(y=>keysTest.at(40,y),y+3),sharp+1);assert.equal(await page.evaluate(y=>keysTest.at(40,y),rows[i+1][1]-3),sharp-1);
  assert.equal(await page.evaluate(y=>keysTest.at(60,y),middle),null,'Beside the keyboard begins the music');
  // The music runs beneath it: the keyboard's picture does not change.
  await page.evaluate(()=>keysTest.pan(3));assert.equal(await drawn(),atRest);const beat=await page.evaluate(()=>keysTest.beat());
  // Pressed, slid on to the next key, let go: it sounds, the key goes down and comes back, the music stays where it is.
  await page.mouse.move(roll.x+8,roll.y+middle);await page.mouse.down();await still();const down=await drawn();assert.notEqual(down,atRest);
  await page.screenshot({path:path.join(out,`${name}-down.png`)});
  const next=rows[i+1],nextMiddle=(next[1]+rows[i+2][1])/2;await page.mouse.move(roll.x+8,roll.y+nextMiddle);await still();assert.notEqual(await drawn(),down);
  assert.deepEqual(await page.evaluate(()=>played),[sharp,sharp-1]);
  await page.mouse.up();await still();assert.equal(await drawn(),atRest,'Every key is back at rest');
  assert.equal(await page.evaluate(()=>keysTest.beat()),beat);
  // With the music only on request.
  const during=on=>page.evaluate(async on=>{keysTest.follow(on);const b=keysTest.beat();for(let i=0;i<12;i++){keysTest.draw(b,true);await new Promise(r=>setTimeout(r,16));}const picture=document.querySelector('#roll-keys').toDataURL();keysTest.follow(false);return picture;},on);
  assert.equal(await during(false),atRest);assert.notEqual(await during(true),atRest);
  assert.deepEqual(errors,[]);console.log('KEYS',name,'PASS');await context.close();
 }));
}finally{await browser.close();await server.close();}
