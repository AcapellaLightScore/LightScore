// One photo and one PDF page through the app of `npm run scan:local`: upload, worker, real homr, review, import.
// A disposable database and bucket; the model's answers come from two stored runs, so nothing is paid.
// From the repository root, after `npm run scan:local` has built the image (needs compose.yaml's storage and a browser):
//   SCANEVAL_DATA=<data folder> [CHROMIUM_PATH=<browser>] node eval/scan/tools/app_e2e/e2e.mjs
// Private and not in the repository: $SCANEVAL_DATA/runs/recorded-e2e.nosync (in/, direct-bleak/, direct-river/).
import { spawnSync } from 'node:child_process';import { randomUUID } from 'node:crypto';import fs from 'node:fs';import { tmpdir } from 'node:os';import { fileURLToPath } from 'node:url';import { createRequire } from 'node:module';
const req0=createRequire(process.cwd()+'/x.js');const {chromium}=req0('playwright');const pg=req0('pg');const {S3Client,CreateBucketCommand,ListObjectsV2Command,DeleteObjectCommand,DeleteBucketCommand}=req0('@aws-sdk/client-s3');
const {createTestContainers}=await import(process.cwd()+'/scripts/test-containers.mjs');
if(!process.env.SCANEVAL_DATA)throw Error('SCANEVAL_DATA is not set');
const REC=process.env.SCANEVAL_DATA+'/runs/recorded-e2e.nosync',TOOL=fileURLToPath(new URL('.',import.meta.url)),S=fs.mkdtempSync(tmpdir()+'/scan-e2e-');fs.mkdirSync(S+'/shots');
const IMAGE=process.env.SCAN_E2E_IMAGE??'lightscore-scan-local';
const id=process.pid,P=3199,base=`http://127.0.0.1:${P}`,bucket=`scan-local-test-${id}`;
const docker=a=>{const r=spawnSync('docker',a,{encoding:'utf8'});if(r.status!==0)throw Error(r.stderr);return r.stdout.trim();};
const t0=Date.now(),say=(...a)=>console.log(((Date.now()-t0)/1000).toFixed(0)+'s',...a);
const fx=await createTestContainers();const mine=[];let browser,db;
const s3=new S3Client({endpoint:'http://127.0.0.1:28333',region:'us-east-1',forcePathStyle:true,requestChecksumCalculation:'WHEN_REQUIRED',credentials:{accessKeyId:'local-only',secretAccessKey:'local-only'}});
try{
 const pgn=`scan-e2e-pg-${id}`;await fx.run(['--rm=false','-d','--name',pgn,'-e','POSTGRES_PASSWORD=fixture-only','-e','POSTGRES_DB=fixture','-p','127.0.0.1::5432','postgres:17-alpine']);
 const port=docker(['port',pgn,'5432']).split(':').at(-1);for(let i=0;i<80;i++){if(spawnSync('docker',['exec',pgn,'pg_isready','-h','127.0.0.1','-U','postgres']).status===0)break;await new Promise(r=>setTimeout(r,250));}
 const url=h=>`postgres://postgres:fixture-only@${h}:${port}/fixture`;db=new pg.Pool({connectionString:url('127.0.0.1')});
 const env={NODE_ENV:'development',DATABASE_URL:url('host.docker.internal'),S3_ENDPOINT:'http://host.docker.internal:28333',S3_PUBLIC_ENDPOINT:'http://127.0.0.1:28333',S3_BUCKET:bucket,S3_ACCESS_KEY_ID:'local-only',S3_SECRET_ACCESS_KEY:'local-only',TRANSCRIPTION_ENGINE:'scaneval',TRANSCRIPTION_PROVIDER:'openai',TRANSCRIPTION_WORKER_CONCURRENCY:'1',BETTER_AUTH_SECRET:'isolated-fixture-secret-at-least-32-characters',BETTER_AUTH_URL:base,TRUSTED_ORIGINS:base,MAIL_TRANSPORT:'capture',OPENAI_API_KEY:'not-a-key'};
 const e=(o={})=>Object.entries({...env,...o}).flatMap(([k,v])=>['-e',`${k}=${v}`]);
 docker(['run','--rm',...e(),IMAGE,'node','--import','tsx','scripts/migrate.ts']);say('migrated');
 for(const [n,a,c] of [['web',['-p',`127.0.0.1:${P}:3000`],[]],['worker',['-e','SCANEVAL_BIN=/tool/run','-v',`${REC}:/rec:ro`,'-v',`${TOOL}:/tool:ro`],['node','--import','tsx','server/transcription-worker.ts']]]){const name=`scan-e2e-${n}-${id}`;docker(['run','-d','--init','--name',name,...e(),...a,IMAGE,...c]);mine.push(name);}
 let ready;for(let i=0;i<60;i++){try{ready=await (await fetch(base+'/readyz')).json();if(ready.status==='ready')break;}catch{}await new Promise(r=>setTimeout(r,500));}say('ready',JSON.stringify(ready));
 browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});const ctx=await browser.newContext({viewport:{width:1440,height:1000},locale:'de-DE'}),page=await ctx.newPage();page.on('pageerror',x=>say('PAGEERROR',x.message));
 await ctx.addInitScript(()=>{localStorage.setItem('ai-capella-intro-off','1');localStorage.setItem('ai-capella-lang','de');});
 const api=async(p,m='GET',b)=>{const r=await ctx.request.fetch(base+'/api'+p,{method:m,headers:{Origin:base},...(b?{data:b}:{})});if(!r.ok())throw Error(`${p} ${r.status()} ${await r.text()}`);return r.json();};
 const email=`t-${randomUUID()}@example.test`,password='Scan-fixture-password-42';await api('/auth/sign-up/email','POST',{email,password,name:'T'});await db.query('update "user" set email_verified=true');await api('/auth/sign-in/email','POST',{email,password});
 const ens=await api('/ensembles','POST',{name:'Testchor'});await page.goto(base+'/app');await page.waitForTimeout(2000);if(await page.locator('#mode-solo-btn').isVisible().catch(()=>false)){await page.screenshot({path:S+'/shots/landing.png'});}
 const add=page.locator('#import-btn');if(!await add.isVisible().catch(()=>false)){for(const b of ['#mode-ensemble-btn','#mode-solo-btn'])if(await page.locator(b).isVisible().catch(()=>false)){await page.locator(b).click();break;}}
 await add.waitFor({timeout:15000});
 for(const [kind,sel,file] of [['photo','input[accept="image/jpeg,image/png,image/webp"]','bleak.jpg'],['pdf','input[accept="application/pdf"]','river.pdf']]){
  await add.click();await page.getByRole('menuitem',{name:'Aus Noten lesen',exact:true}).click();await page.locator(sel).setInputFiles(`${REC}/in/${file}`);await page.locator('#tx-title').fill('Test '+kind);await page.locator('.tx-start').click();say('uploaded',kind);if(kind==='photo'){await page.locator('.tx-job').first().waitFor();await page.screenshot({path:S+'/shots/running.png'});}
 }
 // The lines grow with what has really been read: the page is left alone, only its own events may move it.
 const reads={};let rows;for(let i=0;i<200;i++){rows=(await db.query("select id,state,failure_reason,options,(provenance->>'read')::float8 as read from transcription_jobs order by created_at")).rows;
  for(const r of rows){const seen=reads[r.id]??=[];if(r.state==='running'&&r.read!==null&&r.read!==seen.at(-1)){seen.push(r.read);await page.waitForTimeout(2500);await page.locator(`[data-job="${r.id}"]`).screenshot({path:`${S}/shots/read-${r.options.title.split(' ')[1]}-${String(Math.round(r.read*100)).padStart(3,'0')}.png`}).catch(e=>{if(!/not attached/.test(e.message))throw e;/* finished meanwhile */});}}
  if(rows.length===2&&rows.every(r=>['completed','failed'].includes(r.state)))break;await new Promise(r=>setTimeout(r,1000));}
 for(const r of rows){say(r.options.title,r.state,r.failure_reason??'');const seen=reads[r.id];say('read',seen.map(x=>Math.round(x*100)+' %').join(' '));if(!seen.some(x=>x>0&&x<1)||seen.some((x,i)=>i&&x<seen[i-1])){process.exitCode=1;say('the reading did not grow step by step');}if(r.state!=='completed'){process.exitCode=1;continue;}const xml=await (await ctx.request.get(`${base}/api/ensembles/${ens.id}/transcriptions/${r.id}/result`)).text();const w=r.options.title.endsWith('pdf')?'river':'bleak';fs.writeFileSync(`${S}/${w}.linux.xml`,xml);
  const norm=x=>x.replace(/\bP[0-9a-f]{20,}\b/g,'P').replace(/<encoding-date>.*?<\/encoding-date>/g,'').replace(/id="[^"]*"/g,'');const mac=fs.readFileSync(`${REC}/direct-${w}/prediction.sung.musicxml`,'utf8');const same=norm(xml)===norm(mac);if(!same)process.exitCode=1;say(w,'same as on the Mac:',same);}
 say('calls',JSON.stringify((await db.query('select outcome,estimated_cost,error_kind from provider_calls')).rows));
 await page.reload();await page.locator('.tx-job').first().waitFor();await page.waitForTimeout(1000);await page.screenshot({path:S+'/shots/done.png'});
 // The comparison: original and notes beside each other, an uncertain place opens as a close-up, listening lights the measure on both sides.
 const pairs=async()=>{await page.locator('.tx-pair').first().waitFor({timeout:30000});await page.locator('.tx-strip canvas[data-ready]').first().waitFor({timeout:30000});};
 const button=name=>page.locator('dialog').getByRole('button',{name,exact:true});
 await page.getByRole('button',{name:'Vergleichen',exact:true}).first().click();await pairs();await page.waitForTimeout(1500);await page.screenshot({path:S+'/shots/beside.png'});
 if(await page.locator('.tx-stage').getAttribute('data-view')!=='beside')throw Error('beside each other first');
 // A file of one's own that looks closer at the comparison (default export, given the page).
 if(process.env.SCAN_E2E_LOOK)await (await import(process.env.SCAN_E2E_LOOK)).default({page,button,say});
 const view=async want=>{const is=await page.locator('.tx-stage').getAttribute('data-view');if(is!==want)throw Error(`the view is ${is}, not ${want}`);},left=()=>page.locator('.tx-progress > :not([data-seen])').count(),back=async()=>{await page.locator('.tx-head').getByRole('button',{name:'Zurück zur Übersicht',exact:true}).click();await view('beside');};
 const open=await left(),next=button('Stellen ansehen');if(open){await next.click();await page.waitForTimeout(800);await page.screenshot({path:S+'/shots/close-up.png'});await view('band');await back();}else say('no uncertain place');
 const name=page.locator('.tx-voices button').first();await name.click();if(await name.getAttribute('aria-pressed')!=='true'||!await page.locator('.tx-voices [data-mute]').count())throw Error('one voice alone');await name.click();if(await page.locator('.tx-voices [data-mute]').count())throw Error('everyone again');
 await page.locator('.tx-play').click();await page.waitForFunction(()=>document.querySelector('.tx-play').getAttribute('aria-label')==='Pause');await page.locator('.tx-now[data-on]').first().waitFor({state:'attached',timeout:15000});await page.waitForTimeout(600);await page.screenshot({path:S+'/shots/listen.png'});await page.locator('.tx-play').click();say('listened');
 // One note a line higher, one place settled: kept beside the reading, and in the song that is taken over.
 const change=async()=>{const kept=page.waitForResponse(r=>r.url().endsWith('/edits'));await page.locator('.tx-stage').focus();await page.keyboard.press('Enter');await page.locator('.tx-picked').first().waitFor({state:'attached'});await page.keyboard.press('ArrowUp');const r=await kept;if(!r.ok())throw Error('not kept '+r.status());return r.json();};
 if(open){await next.click();await button('Ja, stimmt so').click();if(await left()!==open-1)throw Error('one place less');if(open>1)await back();}
 await page.locator('.tx-stage').focus();await page.keyboard.press('Enter');await view('band');await change();await page.waitForTimeout(700);await page.screenshot({path:S+'/shots/changed.png'});
 // What was changed is said, and asks for a yes.
 await page.locator('.tx-changed').getByRole('button',{name:'So übernehmen',exact:true}).click();await page.waitForTimeout(300);if(await page.locator('.tx-changed').count())throw Error('accepted, and still asking');if(await page.locator('.tx-stage').getAttribute('data-view')==='band')await back();
 const song=async v=>{const p=(await db.query('select id,ensemble_id from music_pieces')).rows[0];return (await ctx.request.get(`${base}/api/ensembles/${p.ensemble_id}/pieces/${p.id}/versions/${v}`)).text();},plainNotes=x=>x.replace(/id="[^"]*"/g,'');
 const jobOf=async()=>(await db.query("select result_xml,provenance->'edits' as edits from transcription_jobs where imported_piece_id is not null")).rows[0];
 const take=button('Übernehmen'),imp=page.waitForResponse(r=>r.url().endsWith('/import'));await take.click();say('import',(await imp).status());await page.waitForTimeout(2500);await page.screenshot({path:S+'/shots/imported.png'});
 // Later, from the song: the same comparison, only without the button that takes it over.
 await page.locator('#library-back-btn').click();await page.locator('.song-more').first().click();await page.getByRole('menuitem',{name:'Mit dem Original vergleichen',exact:true}).click();await pairs();await page.screenshot({path:S+'/shots/from-the-song.png'});if(await button('Übernehmen').count())throw Error('already taken over');say('back from the song');
 const j=await jobOf(),first=await song(1);if(!j.edits.cells.length||plainNotes(first)===plainNotes(j.result_xml))throw Error('the change is not in the song');say('changed cells',j.edits.cells.length,'settled',j.edits.settled.length);
 // A change made later goes into the song on request, as a new version.
 if(await button('Lied aktualisieren').isVisible())throw Error('nothing new for the song yet');await page.locator('.tx-notes .tx-cell').nth(1).click({force:true});await view('band');await change();await back();await button('Lied aktualisieren').waitFor();await page.screenshot({path:S+'/shots/newer-than-the-song.png'});
 const updated=page.waitForResponse(r=>r.url().endsWith('/update-song'));await button('Lied aktualisieren').click();say('update',(await updated).status());await page.waitForTimeout(2500);await page.screenshot({path:S+'/shots/updated.png'});if(await song(2)===first)throw Error('the song did not change');if((await jobOf()).result_xml!==j.result_xml)throw Error('the reading itself was changed');
 // A scan from before the comparison existed: the earlier view, which says so, with the original beside it.
 await db.query("update transcription_jobs set provenance=provenance #- '{engine,compare}' where imported_piece_id is not null");
 await page.locator('#library-back-btn').click();await page.locator('.song-more').first().click();await page.getByRole('menuitem',{name:'Mit dem Original vergleichen',exact:true}).click();await page.getByText('Dieser Scan ist älter').waitFor();await page.locator('dialog img').first().waitFor();await page.waitForTimeout(1500);await page.screenshot({path:S+'/shots/older-scan.png'});say('older scan');
}catch(x){console.error(x.message);process.exitCode=1;await browser?.contexts()[0]?.pages()[0]?.screenshot({path:S+'/shots/fail.png'}).catch(()=>{});}
finally{for(const n of mine){fs.writeFileSync(`${S}/${n.split('-')[2]}.log`,spawnSync('docker',['logs',n],{encoding:'utf8'}).stdout+'\n'+spawnSync('docker',['logs',n],{encoding:'utf8'}).stderr);spawnSync('docker',['rm','-f',n]);}
 await browser?.close();await db?.end();try{const l=await s3.send(new ListObjectsV2Command({Bucket:bucket}));for(const o of l.Contents??[])await s3.send(new DeleteObjectCommand({Bucket:bucket,Key:o.Key}));await s3.send(new DeleteBucketCommand({Bucket:bucket}));}catch{}
 await fx.close();say('end, screenshots and logs in',S);}
