import {
  ensembleSchema,
  memberSchema,
  invitationSchema,
  metadataSchema,
} from "../src/api/domain";
import { test, after, afterEach } from "node:test";
import assert from "node:assert/strict";
import { setTimeout as delay } from "node:timers/promises";
import { io as connect } from "socket.io-client";
process.env.NODE_ENV = "test";
process.env.MAIL_TRANSPORT = "capture";
process.env.PORT = (process.env.TEST_APP_PORT ?? "23001");
process.env.BETTER_AUTH_URL = `http://localhost:${process.env.PORT}`;
process.env.TRUSTED_ORIGINS = `http://localhost:${process.env.PORT}`;
process.env.TZ = "America/New_York";
const { server, io } = await import("../server/start");
const { pool } = await import("../server/db/index.server");
afterEach(async()=>{
 // Each scenario owns its jobs; unfinished projection/admission fixtures must not
 // become work claimed by the next scenario's worker.
 await pool.query("update job_pages set state='cancelled',lease_owner=null,lease_expires_at=null where state in ('queued','running')");
 await pool.query("update transcription_jobs set state='cancelled' where state in ('queued','running')");
});

const { captureMail } = await import("../server/mail.server");
const { clock } = await import("../server/domain-http.server");
const base = process.env.BETTER_AUTH_URL;
after(async () => {
  await new Promise<void>((r) => io.close(() => r()));
  server.close();
  await pool.end();
});
async function request(
  path: string,
  method = "GET",
  body?: unknown,
  cookie = "",
) {
  const input = body as any;
  const upload = method === "POST" && /\/pieces(?:\/[^/]+\/versions)?$/.test(path) && input?.content;
  return fetch(base + "/api/" + path, {
    method,
    headers: { ...(method==='POST' && /\/transcriptions$/.test(path)?{'idempotency-key':crypto.randomUUID()}:{}), origin: base, cookie, "Content-Type": upload && input.content.format === "musicxml" ? "text/xml" : "application/json",
      ...(upload && input.title ? {"x-score-title":encodeURIComponent(input.title)} : {}),
      ...(upload && input.idempotencyKey ? {"idempotency-key":input.idempotencyKey} : {}),
      ...(upload && input.expectedRevision ? {"x-expected-revision":String(input.expectedRevision)} : {}) },
    body: upload ? (input.content.format === "musicxml" ? input.content.body : JSON.stringify(input.content.body)) : body === undefined ? undefined : JSON.stringify(body),
  });
}
async function ok(path: string, method = "GET", body?: unknown, cookie = "") {
  const r = await request(path, method, body, cookie);
  assert.ok(r.ok, `${method} ${path}: ${r.status} ${await r.clone().text()}`);
  const data = await r.json();
  for (const value of Array.isArray(data) ? data : [data]) {
    if (value?.membershipId) ensembleSchema.parse(value);
    else if (value?.userId && value?.capabilities) memberSchema.parse(value);
    else if (value?.deliveryState) invitationSchema.parse(value);
    else if (value?.contentHash && value?.settings) metadataSchema.parse(value);
  }
  return data;
}
async function register(
  email = `${crypto.randomUUID()}@example.test`,
  callbackURL = base + "/?state=verified",
) {
  const password = "domain-fixture-password-42";
  const response = await ok("auth/sign-up/email", "POST", {
    email,
    password,
    name: "Singer",
    callbackURL,
  });
  for (
    let n = 0;
    n < 100 && !captureMail.messages.some((m) => m.to === email && m.text.includes("/api/auth/verify-email?"));
    n++
  )
    await delay(10);
  const link = captureMail.messages
    .filter((m) => m.to === email && m.text.includes("/api/auth/verify-email?"))
    .at(-1)!
    .text.match(/https?:\/\/\S+/)![0];
  return { email, password, response, link };
}
async function signin(a: { email: string; password: string }) {
  const r = await request("auth/sign-in/email", "POST", a);
  assert.equal(r.status, 200, await r.clone().text());
  const cookie = r.headers
    .getSetCookie()
    .map((s) => s.split(";")[0])
    .join("; ");
  const user = await ok("me", "GET", undefined, cookie);
  return { cookie, id: user.user.id, email: a.email };
}
async function account() {
  const a = await register();
  await ok("auth/verify-email-password", "POST", {token:new URL(a.link).searchParams.get("token"),password:a.password});
  return signin(a);
}

const { S3Client,CreateBucketCommand,ListObjectsV2Command,DeleteObjectsCommand,DeleteBucketCommand }=await import('@aws-sdk/client-s3');
const {PDFDocument}=await import('pdf-lib');
const sharp=(await import('sharp')).default;
const {TranscriptionWorker}=await import('../server/transcription.server');
const {FakeProvider,FakeAssembler}=await import('../server/transcription-provider.server');
const {EngineWorker}=await import('../server/transcription-engine-worker.server');
const {ScanevalEngine,scanevalIdentity}=await import('../server/transcription-engine.server');
const {sourceLimits,cleanupDerived,cleanupObjects}=await import('../server/originals.server');
const {env}=await import('../server/env.server');
const s3=new S3Client({endpoint:env.S3_ENDPOINT,region:env.S3_REGION,forcePathStyle:true,credentials:{accessKeyId:env.S3_ACCESS_KEY_ID!,secretAccessKey:env.S3_SECRET_ACCESS_KEY!}});
await s3.send(new CreateBucketCommand({Bucket:env.S3_BUCKET}));
after(async()=>{const objects=await s3.send(new ListObjectsV2Command({Bucket:env.S3_BUCKET}));if(objects.Contents?.length)await s3.send(new DeleteObjectsCommand({Bucket:env.S3_BUCKET,Delete:{Objects:objects.Contents.map(o=>({Key:o.Key!}))}}));await s3.send(new DeleteBucketCommand({Bucket:env.S3_BUCKET}));s3.destroy();});
async function upload(e:string,cookie:string,bytes:Uint8Array){return fetch(base+'/api/ensembles/'+e+'/originals',{method:'POST',headers:{origin:base,cookie,'x-original-filename':'score.png'},body:bytes as BodyInit});}
const png=await sharp({create:{width:16,height:16,channels:3,background:'white'}}).png().toBuffer();
async function setup(){const lead=await account();const e=await ok('ensembles','POST',{name:'Transcription fixture',kind:'choir'},lead.cookie);const r=await upload(e.id,lead.cookie,png);assert.equal(r.status,201,await r.clone().text());return {lead,e,source:await r.json()};}
async function job(e:string,cookie:string,source:string,key=crypto.randomUUID()){const r=await fetch(base+`/api/ensembles/${e}/transcriptions`,{method:'POST',headers:{origin:base,cookie,'content-type':'application/json','idempotency-key':key},body:JSON.stringify({sourceObjects:[source]})});assert.equal(r.status,201,await r.clone().text());return r.json();}
async function view(e:string,cookie:string,j:string){return ok(`ensembles/${e}/transcriptions/${j}`,'GET',undefined,cookie);}
test('private originals validate content and bounds, dedupe and authorize without auditing reads',async()=>{
 const {lead,e,source}=await setup();const outsider=await account();
 assert.equal((await upload(e.id,lead.cookie,Buffer.from('not an image'))).status,422);
 const limit=sourceLimits.photo;sourceLimits.photo=10;try{assert.equal((await upload(e.id,lead.cookie,png)).status,413);}finally{sourceLimits.photo=limit;}
 const pixels=sourceLimits.pixels;sourceLimits.pixels=10;try{assert.equal((await upload(e.id,lead.cookie,png)).status,422);}finally{sourceLimits.pixels=pixels;}
 const pdf=await PDFDocument.create();pdf.addPage();pdf.addPage();const pages=sourceLimits.pages;sourceLimits.pages=1;try{assert.equal((await upload(e.id,lead.cookie,await pdf.save())).status,422);}finally{sourceLimits.pages=pages;}
 const again=await upload(e.id,lead.cookie,png);assert.equal((await again.json()).id,source.id);
 const path=`ensembles/${e.id}/originals/${source.id}`;
 assert.equal((await request(path,'GET',undefined,outsider.cookie)).status,404);
 assert.equal((await request(`ensembles/${e.id}/originals/guessed-key`,'GET',undefined,lead.cookie)).status,404);
 const streamed=await request(path,'GET',undefined,lead.cookie);assert.deepEqual(Buffer.from(await streamed.arrayBuffer()),png);
 const signed=await fetch(base+'/api/'+path+'?signed=1',{headers:{cookie:lead.cookie},redirect:'manual'});assert.equal(signed.status,302);const url=new URL(signed.headers.get('location')!);assert.equal(url.searchParams.get('X-Amz-Expires'),'60');assert.equal((await fetch(url)).status,200);
 assert.equal((await pool.query("select count(*)::int n from audit_events where target_id=$1 and action='original.access'",[source.id])).rows[0].n,0);
 assert.equal((await pool.query("select count(*)::int n from audit_events where target_id=$1 and action='original.upload'",[source.id])).rows[0].n,1);
});
test('durable jobs complete, immutable destination and concurrent import creates one validated piece',async()=>{
 const {lead,e,source}=await setup();const key=crypto.randomUUID();const j=await job(e.id,lead.cookie,source.id,key);assert.equal((await job(e.id,lead.cookie,source.id,key)).id,j.id);
 const worker=new TranscriptionWorker();assert.equal(await worker.tick(),true);const done=await view(e.id,lead.cookie,j.id);assert.equal(done.state,'completed');assert.equal(done.pages[0].state,'completed');
 const other=await ok('ensembles','POST',{name:'Other',kind:'band'},lead.cookie);assert.equal((await request(`ensembles/${other.id}/transcriptions/${j.id}`,'GET',undefined,lead.cookie)).status,404);
 const imports=await Promise.all(Array.from({length:4},()=>ok(`ensembles/${e.id}/transcriptions/${j.id}/import`,'POST',{},lead.cookie)));assert.equal(new Set(imports.map(p=>p.id)).size,1);assert.equal(imports[0].ensembleId,e.id);
 const v=(await pool.query('select timing from score_versions where piece_id=$1',[imports[0].id])).rows[0];assert.ok(v.timing);
});
test('failure reasons, bounded automatic retry and explicit retry preserves complete pages',async()=>{
 const {lead,e,source}=await setup();
 for(const reason of ['provider_refusal','provider_timeout','rate_limited','invalid_output','truncated'] as const){
 const j=await job(e.id,lead.cookie,source.id);const worker=new TranscriptionWorker(new FakeProvider(()=>reason));
 for(let n=0;n<env.TRANSCRIPTION_MAX_ATTEMPTS;n++){await pool.query('update job_pages set next_attempt_at=$2 where job_id=$1',[j.id,new Date(0)]);await worker.tick();}
 const state=await view(e.id,lead.cookie,j.id);assert.equal(state.state,'failed');assert.equal(state.failure_reason,reason);assert.equal(state.pages[0].attempts,['provider_timeout','rate_limited'].includes(reason)?3:reason==='invalid_output'?2:1);
 if(reason==='truncated')assert.equal(state.pages[0].review_reason,'truncated');
 await ok(`ensembles/${e.id}/transcriptions/${j.id}/retry`,'POST',{},lead.cookie);await new TranscriptionWorker().tick();assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');
 }
 const second=await sharp({create:{width:17,height:16,channels:3,background:'white'}}).png().toBuffer();const src=await (await upload(e.id,lead.cookie,second)).json();
 const j=await ok(`ensembles/${e.id}/transcriptions`,'POST',{sourceObjects:[source.id,src.id]},lead.cookie);
 const worker=new TranscriptionWorker(new FakeProvider(p=>p.pageIndex===1?'provider_refusal':'success'));await worker.tick();await worker.tick();
 const completed=(await pool.query('select id,attempts from job_pages where job_id=$1 and state=\'completed\'',[j.id])).rows[0];
 await ok(`ensembles/${e.id}/transcriptions/${j.id}/retry`,'POST',{},lead.cookie);await new TranscriptionWorker().tick();assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');assert.equal((await pool.query('select attempts from job_pages where id=$1',[completed.id])).rows[0].attempts,completed.attempts);
});
test('cancel and emergency pause retain work, revocation prevents provider invocation, cleanup retains originals',async()=>{
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);
 await pool.query('insert into transcription_control(id,paused) values(1,true) on conflict(id) do update set paused=true');assert.equal(await new TranscriptionWorker().tick(),false);assert.equal((await view(e.id,lead.cookie,j.id)).stage,'processing_paused');
 await pool.query('update transcription_control set paused=false');await ok(`ensembles/${e.id}/transcriptions/${j.id}/cancel`,'POST',{},lead.cookie);assert.equal(await new TranscriptionWorker().tick(),false);
 await ok(`ensembles/${e.id}/transcriptions/${j.id}/retry`,'POST',{},lead.cookie);
 const successor=await account();await pool.query('insert into memberships(ensemble_id,user_id,is_lead) values($1,$2,true)',[e.id,successor.id]);
 await pool.query('update memberships set is_lead=false where ensemble_id=$1 and user_id=$2',[e.id,lead.id]);let calls=0;await new TranscriptionWorker(new FakeProvider(()=>{calls++;return 'success';})).tick();assert.equal(calls,0);assert.equal((await pool.query('select failure_reason from transcription_jobs where id=$1',[j.id])).rows[0].failure_reason,'permission_revoked');
 assert.equal((await request(`ensembles/${e.id}/originals/${source.id}`,'GET',undefined,lead.cookie)).status,404);
 await pool.query('update memberships set is_lead=true where ensemble_id=$1',[e.id]);
 await pool.query("insert into stored_objects(ensemble_id,object_key,kind,size,content_type,sha256,provenance,state,created_at) values($1,$2,'derived',1,'text/plain','derived','{}','ready',$3)",[e.id,`ensembles/${e.id}/derived/test`,new Date(0)]);
 const liveKey=(await pool.query('select object_key from stored_objects where id=$1',[source.id])).rows[0].object_key;await pool.query("insert into object_deletions(object_key,created_at) values($1,$2) on conflict do nothing",[liveKey,new Date(0)]);
 assert.equal(await cleanupDerived(new Date()),1);await pool.query("update object_deletions set created_at=$1",[new Date(0)]);await cleanupObjects();assert.equal((await request(`ensembles/${e.id}/originals/${source.id}`,'GET',undefined,lead.cookie)).status,200);
});
test('worker process death recovers expired leases under a frozen non-UTC clock',async()=>{
 const {spawn}=await import('node:child_process');const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);
 const child=spawn(process.execPath,['--import','tsx','--input-type=module','-e',`import {TranscriptionWorker} from './server/transcription.server.ts';import {FakeProvider} from './server/transcription-provider.server.ts';await new TranscriptionWorker(new FakeProvider(()=> 'success',60000)).tick();`],{cwd:process.cwd(),env:process.env,stdio:'pipe'});
 let errors='';child.stderr.on('data',c=>{errors+=c;});
 const exited=new Promise(resolve=>child.once('exit',resolve));
 try{
 for(let i=0;i<150;i++){const p=(await pool.query('select state from job_pages where job_id=$1',[j.id])).rows[0];if(p.state==='running' && (await pool.query('select 1 from provider_calls where job_id=$1',[j.id])).rowCount)break;await delay(20);}
 assert.equal((await pool.query('select state from job_pages where job_id=$1',[j.id])).rows[0].state,'running',errors);
 child.kill('SIGKILL');await exited;
 await pool.query("update job_pages set lease_expires_at=now()-interval '1 second' where job_id=$1",[j.id]);const now=Date;globalThis.Date=skewDate(now,600000);
 try{await new TranscriptionWorker().tick();}finally{globalThis.Date=now;}
 const done=await view(e.id,lead.cookie,j.id);assert.equal(done.state,'completed');assert.equal(done.pages[0].attempts,2);assert.equal((await pool.query("select outcome from provider_calls where job_id=$1 order by started_at",[j.id])).rows[0].outcome,'abandoned');
 }finally{child.kill('SIGKILL');await exited;}
});
test('transcribe-only access cannot import, edit-only can import, and jobs queue without personal admission caps',async()=>{
 const {lead,e,source}=await setup();const member=await account();await pool.query('insert into memberships(ensemble_id,user_id,ai_transcription) values($1,$2,true)',[e.id,member.id]);
 const j=await job(e.id,member.cookie,source.id);await new TranscriptionWorker().tick();
 assert.equal((await request(`ensembles/${e.id}/transcriptions/${j.id}/import`,'POST',{},member.cookie)).status,403);
 await pool.query('update memberships set ai_transcription=false,edit_music_pieces=true where ensemble_id=$1 and user_id=$2',[e.id,member.id]);
 assert.equal((await request(`ensembles/${e.id}/transcriptions/${j.id}`,'GET',undefined,member.cookie)).status,403);assert.equal((await request(`ensembles/${e.id}/transcriptions/${j.id}/comparison`,'GET',undefined,member.cookie)).status,403);
 assert.equal((await request(`ensembles/${e.id}/transcriptions/${j.id}/import`,'POST',{},member.cookie)).status,200);
 const active=[];for(let i=0;i<3;i++)active.push(await job(e.id,lead.cookie,source.id));
 
 const r=await fetch(base+`/api/ensembles/${e.id}/transcriptions`,{method:'POST',headers:{origin:base,cookie:lead.cookie,'content-type':'application/json','idempotency-key':crypto.randomUUID()},body:JSON.stringify({sourceObjects:[source.id]})});assert.equal(r.status,201);
 for(const a of active)await ok(`ensembles/${e.id}/transcriptions/${a.id}/cancel`,'POST',{},lead.cookie);
});
test('signed GET expires and in-flight cancellation fences the page checkpoint',async()=>{
 const {storage}=await import('../server/storage.server');const {lead,e,source}=await setup();
 const key=(await pool.query('select object_key from stored_objects where id=$1',[source.id])).rows[0].object_key;
 const url=await storage().signedGet(key,1);assert.equal((await fetch(url)).status,200);await delay(2100);assert.equal((await fetch(url)).status,403);
 const j=await job(e.id,lead.cookie,source.id);const work=new TranscriptionWorker(new FakeProvider(()=> 'success',300)).tick();
 for(let i=0;i<50;i++){if((await view(e.id,lead.cookie,j.id)).pages[0].state==='running')break;await delay(10);}
 await ok(`ensembles/${e.id}/transcriptions/${j.id}/cancel`,'POST',{},lead.cookie);await work;const state=await view(e.id,lead.cookie,j.id);assert.equal(state.state,'cancelled');assert.equal(state.pages[0].state,'cancelled');
});
test('permission revoked between pages prevents the next provider call and ensemble jobs queue',async()=>{
 const {lead,e,source}=await setup();const member=await account();await pool.query('insert into memberships(ensemble_id,user_id,ai_transcription) values($1,$2,true)',[e.id,member.id]);
 const j=await ok(`ensembles/${e.id}/transcriptions`,'POST',{sourceObjects:[source.id,source.id]},member.cookie);let calls=0;const worker=new TranscriptionWorker(new FakeProvider(()=>{calls++;return 'uncertain';}));await worker.tick();
 await pool.query('update memberships set ai_transcription=false where ensemble_id=$1 and user_id=$2',[e.id,member.id]);await worker.tick();assert.equal(calls,1);assert.equal((await view(e.id,lead.cookie,j.id)).failure_reason,'permission_revoked');
 await pool.query('update memberships set ai_transcription=true where ensemble_id=$1 and user_id=$2',[e.id,member.id]);
 const active=[];for(let i=0;i<2;i++){active.push(await job(e.id,lead.cookie,source.id));active.push(await job(e.id,member.cookie,source.id));}
 const third=await account();await pool.query('insert into memberships(ensemble_id,user_id,ai_transcription) values($1,$2,true)',[e.id,third.id]);
 const r=await fetch(base+`/api/ensembles/${e.id}/transcriptions`,{method:'POST',headers:{origin:base,cookie:third.cookie,'content-type':'application/json','idempotency-key':crypto.randomUUID()},body:JSON.stringify({sourceObjects:[source.id]})});assert.equal(r.status,201);
 for(const a of active)await ok(`ensembles/${e.id}/transcriptions/${a.id}/cancel`,'POST',{},lead.cookie);
});
test('sysadmin stop and metrics APIs enforce platform role, and sole-member closure deletes originals',async()=>{
 const {lead,e,source}=await setup();
 assert.equal((await request('admin/transcription/control','PUT',{paused:true,reason:'Integration emergency stop'},lead.cookie)).status,404);
 await pool.query("insert into platform_roles(user_id) values($1)",[lead.id]);
 assert.equal((await ok('admin/transcription/control','PUT',{paused:true,reason:'Integration emergency stop'},lead.cookie)).paused,true);
 const j=await job(e.id,lead.cookie,source.id);assert.equal(await new TranscriptionWorker().tick(),false);
 await ok('admin/transcription/control','PUT',{paused:false,reason:'Integration resume'},lead.cookie);env.TRANSCRIPTION_EMERGENCY_STOP='1';try{assert.equal(await new TranscriptionWorker().tick(),false);}finally{env.TRANSCRIPTION_EMERGENCY_STOP='0';}await new TranscriptionWorker().tick();assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');
 const range='admin/transcription/metrics?from=2000-01-01T00:00:00Z&to=2100-01-01T00:00:00Z';const metrics=await ok(range,'GET',undefined,lead.cookie);assert.ok(metrics.some((r:any)=>r.model==='fake-transcription-v1'));
 const key=(await pool.query('select object_key from stored_objects where id=$1',[source.id])).rows[0].object_key;
 await ok('account','DELETE',{deleteEnsembleIds:[e.id],password:'domain-fixture-password-42'},lead.cookie);assert.equal((await pool.query('select 1 from stored_objects where id=$1',[source.id])).rowCount,0);assert.equal((await pool.query('select 1 from object_deletions where object_key=$1',[key])).rowCount,1);
 await pool.query('update object_deletions set created_at=$2 where object_key=$1',[key,new Date(0)]);await cleanupObjects();
 const {storage}=await import('../server/storage.server');await assert.rejects(()=>storage().head(key));
});
test('durable progress notifications reach only current transcribers on authenticated sockets',async()=>{
 const {lead,e,source}=await setup();const ordinary=await account();await pool.query('insert into memberships(ensemble_id,user_id,ai_transcription) values($1,$2,true)',[e.id,ordinary.id]);
 const sockets:ReturnType<typeof connect>[]=[];
 try{
 for(const user of [lead,ordinary]){
 const socket=connect(base,{transports:['websocket'],extraHeaders:{cookie:user.cookie,origin:base}});sockets.push(socket);
 await new Promise<void>((resolve,reject)=>{socket.once('connect',resolve);socket.once('connect_error',reject);});
 const ack=await socket.timeout(2000).emitWithAck('ensemble:join',e.id);assert.equal(ack.ok,true);
 }
 let ordinaryEvents=0;sockets[1].on('transcription:progress',()=>ordinaryEvents++);
 await pool.query('update memberships set ai_transcription=false where ensemble_id=$1 and user_id=$2',[e.id,ordinary.id]);
 const j=await job(e.id,lead.cookie,source.id);
 const received=new Promise<any>((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('missing progress notification')),3000);sockets[0].once('transcription:progress',data=>{clearTimeout(timer);resolve(data);});});
 await new TranscriptionWorker().tick();const progress=await received;assert.equal(progress.jobId,j.id);assert.equal(progress.state,'completed');assert.equal(progress.pages[0].state,'completed');await delay(100);assert.equal(ordinaryEvents,0);
 }finally{for(const socket of sockets)socket.disconnect();}
});
test('sandbox bounds PDF object-stream bombs without growing API memory',async()=>{
 const {createDeflate}=await import('node:zlib');const once=(emitter:any,event:string)=>new Promise<void>((resolve,reject)=>{const done=()=>{emitter.removeListener('error',reject);resolve();};emitter.once(event,done);emitter.once('error',reject);});
 const {writeFile,mkdtemp,rm}=await import('node:fs/promises');const {inspectSource}=await import('../server/originals.server');
 const dir=await mkdtemp('.transcription-tmp/bomb-');
 try{for(const mb of [512,2048]){
 const zip=createDeflate({level:9});const chunks:Buffer[]=[];zip.on('data',c=>chunks.push(c));
 zip.write('10 0 ');const block=Buffer.alloc(1024*1024,32);
 for(let i=0;i<mb;i++)if(!zip.write(block))await once(zip,'drain');
 zip.end('<< /Type /Catalog /Pages 3 0 R >>');await once(zip,'end');const compressed=Buffer.concat(chunks);
 const path=dir+'/'+mb+'.pdf';await writeFile(path,Buffer.concat([Buffer.from(`%PDF-1.5\n4 0 obj\n<< /Type /ObjStm /N 1 /First 5 /Length ${compressed.length} /Filter /FlateDecode >>\nstream\n`),compressed,Buffer.from('\nendstream\nendobj\n1 0 obj\n<< /Type /Catalog /Pages 3 0 R >>\nendobj\n3 0 obj\n<< /Type /Pages /Kids [] /Count 0 >>\nendobj\ntrailer\n<< /Root 1 0 R /Size 5 >>\n%%EOF\n')]));
 const rss=process.memoryUsage().rss;const start=Date.now();let peak=rss;const sample=setInterval(()=>{peak=Math.max(peak,process.memoryUsage().rss);},10);
 try{await assert.rejects(()=>inspectSource(path),(e:any)=>e.code==='source_too_complex');}finally{clearInterval(sample);}
 assert.ok(peak-rss<100*1024*1024);assert.ok(Date.now()-start<12000);
 }}finally{await rm(dir,{recursive:true,force:true});}
});
test('cancel aborts provider and retains its independent ledger entry',async()=>{
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);
 let entered!:()=>void;const ready=new Promise<void>(r=>entered=r);let aborted=false;
 const provider=new FakeProvider();provider.transcribePage=async(_i,_c,_o,signal)=>{entered();return new Promise((_r,reject)=>signal.addEventListener('abort',()=>{aborted=true;reject(new Error('aborted'));},{once:true}));};
 const work=new TranscriptionWorker(provider).tick();await ready;
 await ok(`ensembles/${e.id}/transcriptions/${j.id}/cancel`,'POST',{},lead.cookie);await work;
 assert.equal(aborted,true);const calls=(await pool.query('select * from provider_calls where job_id=$1',[j.id])).rows;assert.equal(calls.length,1);assert.ok(calls[0].finished_at);
});
test('transient authorization infrastructure error retries exactly once then succeeds',async()=>{
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);
 const original=pool.query;let injected=false;
 (pool as any).query=function(...args:any[]){if(!injected && typeof args[0]==='string' && args[0].includes('from memberships')){injected=true;return Promise.reject(new Error('connection terminated'));}return (original as any).apply(pool,args);};
 try{await new TranscriptionWorker().tick();}finally{pool.query=original;}
 const failed=await view(e.id,lead.cookie,j.id);assert.equal(failed.pages[0].failure_reason,'infrastructure_error');assert.equal(failed.pages[0].state,'queued');assert.equal(failed.pages[0].attempts,1);
 await pool.query("update job_pages set next_attempt_at=now() where job_id=$1",[j.id]);await new TranscriptionWorker().tick();assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');
});
test('assembly poison fails only its job and recovery proceeds',async()=>{
 const {lead,e,source}=await setup();const bad=await job(e.id,lead.cookie,source.id);const good=await job(e.id,lead.cookie,source.id);
 await new TranscriptionWorker(new FakeProvider(),undefined,{assemble:async()=>{throw Error('poison');}}).tick();
 assert.equal((await view(e.id,lead.cookie,bad.id)).failure_reason,'assembly_failed');
 await new TranscriptionWorker().recoverAssembly();await new TranscriptionWorker().tick();assert.equal((await view(e.id,lead.cookie,good.id)).state,'completed');
});
test('job projection excludes source internals and large result fragments',async()=>{
 const {lead,e,source}=await setup();const j=await ok(`ensembles/${e.id}/transcriptions`,'POST',{sourceObjects:Array(60).fill(source.id)},lead.cookie);
 await pool.query("update transcription_jobs set result_xml=$2 where id=$1",[j.id,'x'.repeat(100000)]);
 await pool.query("update job_pages set metrics=$2,result_xml=$3 where job_id=$1",[j.id,{result:'x'.repeat(100000)},'x'.repeat(100000)]);
 const projection=await view(e.id,lead.cookie,j.id);assert.ok(JSON.stringify(projection).length<20000);
 for(const key of ['result_xml','request_hash','provenance'])assert.equal(key in projection,false);
 assert.equal('metrics' in projection.pages[0],false);assert.deepEqual(projection.options,{title:'score'});
});
test('worker wall clock skew cannot steal a live database lease',async()=>{
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);
 await pool.query("update job_pages set state='running',lease_owner='other',lease_expires_at=now()+interval '5 minutes' where job_id=$1",[j.id]);
 const original=Date;try{for(const delta of [-600000,600000]){globalThis.Date=skewDate(original,delta);assert.equal(await new TranscriptionWorker().tick(),false);}}finally{globalThis.Date=original;}
 await ok(`ensembles/${e.id}/transcriptions/${j.id}/cancel`,'POST',{},lead.cookie);
});
test('result downloads are inert attachments and shared validation rejects active XML',async()=>{
 const {validateScore}=await import('../server/score-validation.server');
 for(const xml of ['<!DOCTYPE score-partwise><score-partwise/>','<!DOCTYPE x [<!ENTITY a "x">]><score-partwise/>','<html><script/></html>'])await assert.rejects(()=>validateScore(xml,'musicxml'));
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);await new TranscriptionWorker().tick();
 const r=await request(`ensembles/${e.id}/transcriptions/${j.id}/result`,'GET',undefined,lead.cookie);
 assert.equal(r.status,200);assert.equal(r.headers.get('content-type'),'application/octet-stream');assert.match(r.headers.get('content-disposition')!,/^attachment/);assert.equal(r.headers.get('x-content-type-options'),'nosniff');assert.equal(r.headers.get('content-security-policy'),"sandbox; default-src 'none'");
});
test('slow object upload never holds the ensemble transaction lock',async()=>{
 const {uploadOriginal}=await import('../server/originals.server');const {transaction,lockEnsemble}=await import('../server/domain.server');const {lead,e}=await setup();
 const photo=await sharp({create:{width:19,height:19,channels:3,background:'red'}}).png().toBuffer();
 let entered!:()=>void,release!:()=>void;const ready=new Promise<void>(r=>entered=r);const gate=new Promise<void>(r=>release=r);
 const {storage}=await import('../server/storage.server');const store=storage();
 const put=store.put.bind(store);const wrapped={put:async(...args:Parameters<typeof put>)=>{entered();await gate;await put(...args);}};
 const upload=uploadOriginal(lead.id,e.id,new ReadableStream({start(c){c.enqueue(photo);c.close();}}),'safe.png',{...wrapped} as any);
 try{await ready;await Promise.race([transaction(db=>lockEnsemble(db,e.id)),delay(1000).then(()=>{throw Error('upload held ensemble lock');})]);}finally{release();await upload;}
});
test('unsupported image formats, animation, truncated PDFs and mixed sources have distinct codes',async()=>{
 const {lead,e,source}=await setup();
 for(const brand of ['heic','heif','avif']){const r=await upload(e.id,lead.cookie,Buffer.from(`\0\0\0\x18ftyp${brand}\0\0\0\0${brand}`));assert.equal((await r.json()).code,'unsupported_image_format');}
 const r=await upload(e.id,lead.cookie,Buffer.from('%PDF-1.7\ntruncated'));assert.equal((await r.json()).code,'invalid_source');
 const pdf=await PDFDocument.create();pdf.addPage();const p=await (await upload(e.id,lead.cookie,await pdf.save())).json();
 const mixed=await request(`ensembles/${e.id}/transcriptions`,'POST',{sourceObjects:[p.id,source.id]},lead.cookie);assert.equal((await mixed.json()).code,'mixed_sources');
});
test('authorized retrier becomes the billable actor after initiator revocation',async()=>{
 const {lead,e,source}=await setup();const member=await account();await pool.query('insert into memberships(ensemble_id,user_id,ai_transcription) values($1,$2,true)',[e.id,member.id]);
 const j=await job(e.id,member.cookie,source.id);await ok(`ensembles/${e.id}/transcriptions/${j.id}/cancel`,'POST',{},lead.cookie);
 await pool.query('update memberships set ai_transcription=false where ensemble_id=$1 and user_id=$2',[e.id,member.id]);
 await ok(`ensembles/${e.id}/transcriptions/${j.id}/retry`,'POST',{},lead.cookie);await new TranscriptionWorker().tick();assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');
});
test('cleanup failure cannot block transcription ticks',async()=>{
 const {maintainTranscription}=await import('../server/transcription.server');const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);const worker=new TranscriptionWorker();
 await maintainTranscription(worker,async()=>{throw Error('cleanup unavailable');});await worker.tick();assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');
});
test('lease theft retains both provider calls and fences stale output',async()=>{
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);let entered!:()=>void,release!:()=>void;
 const ready=new Promise<void>(r=>entered=r),gate=new Promise<void>(r=>release=r);const provider=new FakeProvider();const transcribe=provider.transcribePage.bind(provider);
 provider.transcribePage=async(i,c,o,_signal)=>{entered();await gate;const value=await transcribe(i,c,o,new AbortController().signal);return {...value,musicxmlFragment:value.musicxmlFragment.replace('</measure>','<!--stale--></measure>')};};
 const first=new TranscriptionWorker(provider).tick();await ready;
 await pool.query("update job_pages set lease_expires_at=now()-interval '1 second' where job_id=$1",[j.id]);await new TranscriptionWorker().tick();release();await first;
 const calls=(await pool.query('select * from provider_calls where job_id=$1',[j.id])).rows;assert.equal(calls.length,2);assert.ok(calls.every(c=>c.finished_at));assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');assert.doesNotMatch((await pool.query('select result_xml from job_pages where job_id=$1',[j.id])).rows[0].result_xml,/stale/);
});
test('emergency pause aborts in-flight calls without spending an attempt',async()=>{
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);let entered!:()=>void;const ready=new Promise<void>(r=>entered=r);const provider=new FakeProvider();
 provider.transcribePage=async(_i,_c,_o,signal)=>{entered();return new Promise((_r,reject)=>signal.addEventListener('abort',()=>reject(Error('aborted')),{once:true}));};
 const work=new TranscriptionWorker(provider).tick();await ready;env.TRANSCRIPTION_EMERGENCY_STOP='1';try{await work;}finally{env.TRANSCRIPTION_EMERGENCY_STOP='0';}
 const p=(await view(e.id,lead.cookie,j.id)).pages[0];assert.equal(p.state,'queued');assert.equal(p.attempts,0);await new TranscriptionWorker().tick();
});
test('parallel uploads dedupe and cross-ensemble/idempotency mismatches fail',async()=>{
 const {lead,e,source}=await setup();const member=await account();await pool.query('insert into memberships(ensemble_id,user_id,ai_transcription) values($1,$2,true)',[e.id,member.id]);const photo=await sharp({create:{width:31,height:32,channels:3,background:'red'}}).png().toBuffer();const same=await Promise.all([upload(e.id,lead.cookie,photo),upload(e.id,member.cookie,photo)]);for(const r of same)assert.equal(r.status,201,await r.clone().text());const ids=await Promise.all(same.map(async r=>(await r.json()).id));assert.equal(ids[0],ids[1]);assert.notEqual(ids[0],source.id);
 const other=await ok('ensembles','POST',{name:'Other',kind:'band'},lead.cookie);
 assert.equal((await request(`ensembles/${other.id}/transcriptions`,'POST',{sourceObjects:[source.id]},lead.cookie)).status,404);
 const key=crypto.randomUUID();await job(e.id,lead.cookie,source.id,key);
 const r=await fetch(base+`/api/ensembles/${e.id}/transcriptions`,{method:'POST',headers:{origin:base,cookie:lead.cookie,'content-type':'application/json','idempotency-key':key},body:JSON.stringify({sourceObjects:[source.id],options:{language:'de'}})});assert.equal(r.status,409);
});
test('polyglot image trailers are rejected',async()=>{
 const {lead,e}=await setup();const poly=await upload(e.id,lead.cookie,Buffer.concat([png,Buffer.from('<html/>')]));assert.equal(poly.status,422);
});
test('animated WebP and encrypted PDF are explicitly rejected',async()=>{
 const {lead,e}=await setup();const raw=Buffer.alloc(16*32*3);raw.fill(255,16*16*3);
 const animated=await sharp(raw,{raw:{width:16,height:32,channels:3,pageHeight:16} as any}).webp({loop:0,delay:[100,100]}).toBuffer();
 assert.equal((await (await upload(e.id,lead.cookie,animated)).json()).code,'animated_image');
 const doc=await PDFDocument.create();doc.addPage();const encrypted=Buffer.from(await doc.save({useObjectStreams:false})).toString('latin1').replace('trailer\n<<','trailer\n<< /Encrypt 1 0 R');
 assert.equal((await (await upload(e.id,lead.cookie,Buffer.from(encrypted,'latin1'))).json()).code,'encrypted_pdf');
});
test('upload idle deadline expires a stalled body',async()=>{
 const {uploadOriginal}=await import('../server/originals.server');const {lead,e}=await setup();const idle=sourceLimits.idleMs;sourceLimits.idleMs=30;
 try{await assert.rejects(()=>uploadOriginal(lead.id,e.id,new ReadableStream({start(c){c.enqueue(png.subarray(0,8));}}),'idle.png',{} as any),(e:any)=>e.code==='upload_timeout');}finally{sourceLimits.idleMs=idle;}
});
test('parallel claim race invokes the provider only once for a page',async()=>{
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);let calls=0;const worker=new TranscriptionWorker(new FakeProvider(()=>{calls++;return 'success';},50));await Promise.all(Array.from({length:8},()=>worker.tick()));assert.equal(calls,1);assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');
});
test('worker refuses a model/prompt pin it does not serve',async()=>{
 const {createJob}=await import('../server/transcription.server');const {lead,e,source}=await setup();const provider=new FakeProvider();provider.model='unserved';
 const j=await createJob(lead.id,e.id,crypto.randomUUID(),[source.id],{},provider);assert.equal(await new TranscriptionWorker().tick(),false);assert.equal((await view(e.id,lead.cookie,j.id)).state,'queued');await pool.query("update transcription_jobs set created_at=now()-interval '1 day' where id=$1",[j.id]);await new TranscriptionWorker().recoverAssembly();assert.equal((await view(e.id,lead.cookie,j.id)).failure_reason,'model_unavailable');assert.equal((await pool.query('select 1 from provider_calls where job_id=$1',[j.id])).rowCount,0);
});
test('inspection child inherits hard address/CPU limits and cannot open sockets',async()=>{
 const {spawnSync}=await import('node:child_process');
 const r=spawnSync('python3',['server/inspection-sandbox.py',process.execPath,'--jitless','--max-old-space-size=192','--input-type=module','-e',`import net from 'node:net';import fs from 'node:fs';const limits=fs.readFileSync('/proc/self/limits','utf8');if(!/Max address space\\s+1610612736\\s+1610612736/.test(limits)||!/Max cpu time\\s+5\\s+6/.test(limits))process.exit(2);net.createConnection({host:'127.0.0.1',port:9}).on('connect',()=>process.exit(3)).on('error',e=>process.exit(e.code==='EPERM'?0:4));`],{timeout:3000,encoding:'utf8'});
 assert.equal(r.status,0,r.stderr);
});

test('Sol HTTP boundary fake completes durable multipage job, imports idempotently and derives player timing',async()=>{
 const {OpenAITranscriptionProvider}=await import('../server/openai-provider.server');const {default:OpenAI}=await import('openai');const {BoundedPageRenderer}=await import('../server/page-renderer.server');const {ScoreAssembler}=await import('../server/score-assembly.server');const {createJob}=await import('../server/transcription.server');
 const {lead,e,source}=await setup();let calls=0;
 const provider=new OpenAITranscriptionProvider('gpt-6.1-sol',new OpenAI({apiKey:'fixture-only',maxRetries:0,fetch:async(_url,init)=>{
 const body=JSON.parse(String(init?.body));assert.equal(body.model,'gpt-6.1-sol');assert.match(body.input[0].content[1].image_url,/^data:image\/png;base64,/);calls++;
 const names=calls===1?['S','A','T','B']:calls===2?['S','A','T','B','Piano']:['S','S2','A','T','B','Piano'];
 const xml=`<score-partwise><part-list>${names.map(n=>`<score-part id="${n}"><part-name>${n}</part-name></score-part>`).join('')}</part-list>${names.map(n=>`<part id="${n}"><measure number="1"><attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes><note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><type>whole</type><lyric><text>Freude</text></lyric></note></measure></part>`).join('')}</score-partwise>`;
 return new Response(JSON.stringify({object:'response',id:`resp_${calls}`,status:'completed',output:[{type:'message',role:'assistant',content:[{type:'output_text',text:JSON.stringify({musicxml:xml,uncertainties:[],flags:[]}),annotations:[]}]}],usage:{input_tokens:100,output_tokens:200}}),{headers:{'content-type':'application/json'}});
 }}));
 const key=crypto.randomUUID();const j=await createJob(lead.id,e.id,key,[source.id,source.id,source.id],{},provider);assert.equal((await createJob(lead.id,e.id,key,[source.id,source.id,source.id],{},provider)).id,j.id);
 const worker=new TranscriptionWorker(provider,new BoundedPageRenderer(),new ScoreAssembler());for(let i=0;i<3;i++)await worker.tick();assert.equal(calls,3);assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');await worker.tick();assert.equal(calls,3);
 const saved=(await pool.query('select provenance,result_xml from transcription_jobs where id=$1',[j.id])).rows[0];assert.equal(saved.provenance.measures.length,18);assert.equal(saved.provenance.validation.structurallyValid,true);const report=await ok(`ensembles/${e.id}/transcriptions/${j.id}/report`,'GET',undefined,lead.cookie);assert.equal(report.measures.length,18);assert.equal('sources' in report,false);assert.equal(report.engine,null);
 const {validateScore}=await import('../server/score-validation.server');const timing=(await validateScore(saved.result_xml,'musicxml',true)).timing!;assert.equal(timing.totalBeats,12);assert.equal(timing.measures.length,3);
 const imported=await ok(`ensembles/${e.id}/transcriptions/${j.id}/import`,'POST',{},lead.cookie);assert.equal((await ok(`ensembles/${e.id}/transcriptions/${j.id}/import`,'POST',{},lead.cookie)).id,imported.id);
 const ledger=(await pool.query('select usage from provider_calls where job_id=$1',[j.id])).rows;assert.equal(ledger.length,3);assert.ok(ledger.every(r=>r.usage.outputTokens===200));
});

test('renderer respects photo EXIF orientation and bounds',async()=>{
 const {BoundedPageRenderer}=await import('../server/page-renderer.server');const {Readable}=await import('node:stream');const image=await sharp({create:{width:80,height:40,channels:3,background:'white'}}).jpeg().withMetadata({orientation:6}).toBuffer();
 const renderer=new BoundedPageRenderer({get:async()=>Readable.from([image])} as any);const out=await renderer.render({objectKey:'fake',sourcePage:1,pageIndex:0,contentType:'image/jpeg'},new AbortController().signal);const meta=await sharp(out.raster!).metadata();assert.equal(meta.width,40);assert.equal(meta.height,80);assert.equal(meta.orientation,undefined);
});

test('usage sysadmin gate and SQL DST half-open buckets retain failed attempts',async()=>{
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);
 const path='admin/transcription/usage?from=2026-03-08T05:00:00Z&to=2026-03-09T04:00:00Z';
 assert.equal((await request(path,'GET',undefined,lead.cookie)).status,404);
 assert.equal((await request(path)).status,404);
 await pool.query("insert into platform_roles(user_id,role) values($1,'sysadmin')",[lead.id]);
 assert.equal((await request('admin/transcription/usage?from=2026-03-08&to=2026-03-09','GET',undefined,lead.cookie)).status,422);
 const excessive=await request('admin/transcription/usage?from=2025-01-01T00:00:00Z&to=2026-02-01T00:00:00Z','GET',undefined,lead.cookie);assert.equal(excessive.status,200);
 const page=(await pool.query('select id from job_pages where job_id=$1',[j.id])).rows[0];
 for(const [i,instant] of ['2026-03-08T04:59:59Z','2026-03-08T05:00:00Z','2026-03-09T03:59:59Z','2026-03-09T04:00:00Z'].entries())await pool.query(`insert into provider_calls(job_id,page_id,attempt,lease_owner,started_at,finished_at,outcome,model,prompt_version,usage,estimated_cost) values($1,$2,$3,$4,$5::timestamptz,$5::timestamptz+$3::int*interval '1 second','failed','usage-fixture','v1',$6,$7)`,[j.id,page.id,i+1,crypto.randomUUID(),instant,{inputTokens:10,outputTokens:20},.25]);
 const {usageSQL}=await import('../server/usage.server');
 const rows=(await pool.query(usageSQL,[new Date('2026-03-08T05:00:00Z'),new Date('2026-03-09T04:00:00Z'),'America/New_York'])).rows.filter(r=>r.model==='usage-fixture');
 assert.equal(rows.length,1);assert.equal(rows[0].day,'2026-03-08');assert.equal(rows[0].calls,2);assert.equal(rows[0].retries,2);assert.equal(Number(rows[0].input_tokens),20);assert.equal(Number(rows[0].estimated_cost_usd),.5);assert.equal(Number(rows[0].estimated_cost_per_page_usd),.5);assert.equal(Number(rows[0].latency_p50_ms),2500);assert.equal(Number(rows[0].latency_p95_ms),2950);
 const response=await ok(path,'GET',undefined,lead.cookie);assert.equal(response.timeZone,env.APP_TIME_ZONE);assert.equal(response.groups.filter((r:any)=>r.model==='usage-fixture').reduce((n:number,r:any)=>n+r.calls,0),2);
 for(const [i,instant] of ['2026-11-01T03:59:59Z','2026-11-01T04:00:00Z','2026-11-02T04:59:59Z','2026-11-02T05:00:00Z'].entries())await pool.query(`insert into provider_calls(job_id,page_id,attempt,lease_owner,started_at,finished_at,outcome,model,prompt_version,usage,estimated_cost) values($1,$2,$3,$4,$5::timestamptz,$5::timestamptz+$3::int*interval '1 second',$6,'fall-fixture','v1',$7,$8)`,[j.id,page.id,i+1,crypto.randomUUID(),instant,i===2?'failed':'completed',{inputTokens:10,outputTokens:20},i===2?null:.25]);
 const fall=(await pool.query(usageSQL,[new Date('2026-11-01T04:00:00Z'),new Date('2026-11-02T05:00:00Z'),'America/New_York'])).rows.filter(r=>r.model==='fall-fixture');assert.equal(fall.length,1);assert.equal(fall[0].day,'2026-11-01');assert.equal(fall[0].calls,2);assert.equal(fall[0].estimated_cost_usd,null);assert.equal(Number(fall[0].known_cost_usd),.25);assert.equal(fall[0].unpriced_calls,1);assert.equal(Number(fall[0].latency_p50_ms),2500);assert.equal(Number(fall[0].latency_p95_ms),2950);assert.equal(fall[0].failed_calls,1);assert.equal(Number(fall[0].completed_latency_p50_ms),2000);assert.equal(Number(fall[0].failed_latency_p95_ms),3000);
 const typed=await ok('admin/transcription/usage?from=2026-11-01T04:00:00Z&to=2026-11-02T05:00:00Z','GET',undefined,lead.cookie);const group=typed.groups.find((r:any)=>r.model==='fall-fixture'&&r.unpriced_calls>0);assert.equal(typeof group.known_cost_usd,'number');assert.equal(typeof group.input_tokens,'number');assert.equal(group.estimated_cost_usd,null);

});

test('assembly validation_busy backs off and explicit retry resets completed pages after assembly failure',async()=>{
 const {DomainError}=await import('../server/domain.server');const {retryJob}=await import('../server/transcription.server');
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);let fail=true;
 const assembler={assemble:async()=>{if(fail)throw new DomainError('validation_busy',503);return new FakeAssembler().assemble([{musicxmlFragment:'<measure><attributes><divisions>1</divisions></attributes><note><rest/><duration>4</duration></note></measure>'} as any]);}};
 const worker=new TranscriptionWorker(new FakeProvider(),undefined,assembler);await worker.tick();assert.equal((await view(e.id,lead.cookie,j.id)).state,'running');
 fail=false;await pool.query("update transcription_jobs set provenance=provenance-'assemblyRetryAt' where id=$1",[j.id]);await worker.recoverAssembly();assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');
 await pool.query("update transcription_jobs set state='failed',failure_reason='assembly_failed' where id=$1",[j.id]);await retryJob(lead.id,e.id,j.id);assert.equal((await view(e.id,lead.cookie,j.id)).pages[0].state,'queued');await new TranscriptionWorker().tick();assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');
});

function skewDate(original:DateConstructor,delta:number):DateConstructor{return new Proxy(original,{construct(target,args){return args.length?Reflect.construct(target,args):new original(original.now()+delta);},get(target,key){return key==='now'?()=>original.now()+delta:Reflect.get(target,key);}});}

test('timeout ledger marks unknown usage and orphan cancellation abandons running calls',async()=>{
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);const provider=new FakeProvider();provider.transcribePage=async()=>{throw new (await import('../server/transcription-provider.server')).ProviderError('provider_timeout',true);};await new TranscriptionWorker(provider).tick();
 const calls=(await pool.query('select usage from provider_calls where job_id=$1',[j.id])).rows;assert.equal(calls[0].usage.usage_unknown,true);
 const metrics=(await pool.query('select metrics from transcription_jobs where id=$1',[j.id])).rows[0].metrics;assert.equal(metrics.estimatedCost,null);assert.equal(metrics.costUnknown,true);assert.equal(metrics.unpricedCalls,1);assert.equal(metrics.knownCostUSD,0);
 const p=(await pool.query('select id from job_pages where job_id=$1',[j.id])).rows[0];await pool.query("insert into provider_calls(job_id,page_id,attempt,lease_owner,model,prompt_version) values($1,$2,2,$3,'fixture','v1')",[j.id,p.id,crypto.randomUUID()]);await ok(`ensembles/${e.id}/transcriptions/${j.id}/cancel`,'POST',{},lead.cookie);assert.equal((await pool.query("select count(*)::int as n from provider_calls where job_id=$1 and outcome='running'",[j.id])).rows[0].n,0);
});

test('original filenames decode safely and failed cleanup rows do not block later objects',async()=>{
 const {sanitizeOriginalFilename}=await import('../server/originals.server');assert.equal(sanitizeOriginalFilename('Caf%C3%A9%E2%80%AE%2Fscore.png'),'Café_score.png');
 const {lead,e,source}=await setup();const download=await request(`ensembles/${e.id}/originals/${source.id}`,'GET',undefined,lead.cookie);assert.match(download.headers.get('content-disposition')!,/score.png/);
 const bad='fixture/bad/'+crypto.randomUUID(),good='fixture/good/'+crypto.randomUUID();await pool.query("insert into object_deletions(object_key,created_at) values($1,now()-interval '2 hours'),($2,now()-interval '2 hours')",[bad,good]);let deleted=false;await cleanupObjects({delete:async(key:string)=>{if(key===bad)throw Error('fixture');if(key===good)deleted=true;}} as any);assert.equal(deleted,true);assert.equal((await pool.query('select 1 from object_deletions where object_key=$1',[good])).rowCount,0);assert.equal((await pool.query("select 1 from object_deletions where object_key=$1 and created_at>now()-interval '1 minute'",[bad])).rowCount,1);
});

test('cover pages persist skipped and invalid musical pages retry before completion',async()=>{
 const {createJob}=await import('../server/transcription.server');const {ScoreAssembler}=await import('../server/score-assembly.server');const {ReferenceRenderer}=await import('../server/transcription-provider.server');const {lead,e,source}=await setup();
 const music='<score-partwise><part-list><score-part id="S"><part-name>Soprano</part-name></score-part></part-list><part id="S"><measure number="1"><attributes><divisions>1</divisions></attributes><note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note></measure></part></score-partwise>';
 const provider={model:'cover-fixture',promptVersion:'v1',transcribePage:async(input:any)=>({musicxmlFragment:input.pageIndex===0?'<score-partwise><part-list/></score-partwise>':music,uncertainties:[],usage:{inputTokens:0,outputTokens:0},model:'cover-fixture',latency:0})};
 const j=await createJob(lead.id,e.id,crypto.randomUUID(),[source.id,source.id],{},provider);const worker=new TranscriptionWorker(provider,new ReferenceRenderer(),new ScoreAssembler());await worker.tick();assert.equal((await view(e.id,lead.cookie,j.id)).pages[0].state,'skipped');await worker.tick();assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');const report=await ok(`ensembles/${e.id}/transcriptions/${j.id}/report`,'GET',undefined,lead.cookie);assert.ok(report.validation.warnings.some((w:any)=>w.code==='skipped_page'));assert.equal(report.measures[0].page,2);
 let calls=0;provider.transcribePage=async()=>({musicxmlFragment:++calls===1?music.replace('<duration>4','<duration>bad'):music,uncertainties:[],usage:{inputTokens:0,outputTokens:0},model:provider.model,latency:0});
 const retry=await createJob(lead.id,e.id,crypto.randomUUID(),[source.id],{},provider);await worker.tick();assert.equal((await view(e.id,lead.cookie,retry.id)).pages[0].state,'queued');await pool.query('update job_pages set next_attempt_at=now() where job_id=$1',[retry.id]);await worker.tick();assert.equal(calls,2);assert.equal((await view(e.id,lead.cookie,retry.id)).state,'completed');
});

test('lease heartbeat derives its interval and tolerates one transient DB error',async()=>{
 const {heartbeatInterval,TranscriptionWorker}=await import('../server/transcription.server');assert.equal(heartbeatInterval(30000),6000);assert.equal(heartbeatInterval(1000),1000);
 const {lead,e,source}=await setup();const {FakeProvider}=await import('../server/transcription-provider.server');const provider=new FakeProvider(()=> 'success',2600);const j=await job(e.id,lead.cookie,source.id);let failed=false;const original=pool.query;const lease=env.TRANSCRIPTION_LEASE_MS;env.TRANSCRIPTION_LEASE_MS=5000;
 pool.query=function(this:typeof pool,...args:any[]){if(String(args[0]).startsWith('update job_pages p set lease_expires_at')&&!failed){failed=true;return Promise.reject(Error('transient heartbeat test'));}return (original as any).apply(this,args);} as any;
 try{await new TranscriptionWorker(provider).tick();assert.equal(failed,true);assert.equal((await pool.query('select state from transcription_jobs where id=$1',[j.id])).rows[0].state,'completed');}finally{pool.query=original;env.TRANSCRIPTION_LEASE_MS=lease;}
});

test('UI endpoints isolate ensembles, validate pages/options and sandbox cached previews',async()=>{
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);const member=await account(),outsider=await account();
 await pool.query('insert into memberships(ensemble_id,user_id) values($1,$2)',[e.id,member.id]);
 const list=`ensembles/${e.id}/transcriptions`,page=`ensembles/${e.id}/originals/${source.id}/pages/1`;
 for(const user of [member,outsider])for(const path of [list,page])assert.ok([403,404].includes((await request(path,'GET',undefined,user.cookie)).status));
 const other=await ok('ensembles','POST',{name:'Other'},lead.cookie);
 for(const path of [`ensembles/${other.id}/transcriptions/${j.id}`,`ensembles/${other.id}/originals/${source.id}/pages/1`])assert.equal((await request(path,'GET',undefined,lead.cookie)).status,404);
 for(const n of ['0','2','1.5'])assert.equal((await request(page.replace(/1$/,n),'GET',undefined,lead.cookie)).status,404);
 for(const options of [{title:'x'.repeat(201)},{title:'a\0b'},{title:'\ud800'},{language:'fr'}])assert.equal((await request(list,'POST',{sourceObjects:[source.id],options},lead.cookie)).status,400);
 const responses=await Promise.all(Array.from({length:4},()=>request(page,'GET',undefined,lead.cookie)));
 for(const response of responses){assert.equal(response.status,200,await response.clone().text());assert.equal(response.headers.get('content-type'),'image/png');assert.equal(response.headers.get('cache-control'),'no-store');assert.equal(response.headers.get('content-security-policy'),'sandbox');await response.arrayBuffer();}
 assert.equal((await pool.query("select count(*)::int n from audit_events where actor_id=$1 and target_id=$2 and action='original.access'",[lead.id,source.id])).rows[0].n,0);
 assert.equal((await pool.query("select count(*)::int n from audit_events where target_id=$1 and action='original.upload'",[source.id])).rows[0].n,1);
 const row=(await pool.query('select options from transcription_jobs where id=$1',[j.id])).rows[0];assert.equal(row.options.title,'score');
});

/** Virtual time for the worker's lease timers: time moves only when the test fires the next due timer. */
function virtualClock(){
 let now=0,seq=0;const timers=new Map<number,{at:number,every?:number,fn:()=>void}>();
 const add=(fn:()=>void,ms:number,every?:number)=>{const id=++seq;timers.set(id,{at:now+ms,every,fn});return id;};
 return {now:()=>now,setTimeout:(fn:()=>void,ms:number)=>add(fn,ms),setInterval:(fn:()=>void,ms:number)=>add(fn,ms,ms),clearTimeout:(id:unknown)=>{timers.delete(id as number);},clearInterval:(id:unknown)=>{timers.delete(id as number);},
  /** Advance to the earliest due timer and run it; false when no timer is pending. */
  runNext(){let next:[number,{at:number,every?:number,fn:()=>void}]|undefined;for(const entry of timers)if(!next||entry[1].at<next[1].at)next=entry;if(!next)return false;const [id,timer]=next;now=timer.at;if(timer.every)timer.at+=timer.every;else timers.delete(id);timer.fn();return true;}};
}

test('persistent or hung heartbeat and stuck rendering release before lease expiry',{timeout:60000},async()=>{
 const {ReferenceRenderer}=await import('../server/transcription-provider.server');const {heartbeatInterval}=await import('../server/lease-deadline');
 for(const mode of ['failed','hung','render','context','legacy-context','call-insert']){
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);const query=pool.query,lease=env.TRANSCRIPTION_LEASE_MS,leaseMs=5000;env.TRANSCRIPTION_LEASE_MS=leaseMs;
 // Each mode stalls the page at one point while the heartbeat fails or hangs; `stalled` resolves once the worker waits there.
 let stall!:()=>void;const stalled=new Promise<void>(resolve=>stall=resolve);const hang=()=>{stall();return new Promise<never>(()=>{});};
 pool.query=function(this:typeof pool,...args:any[]){const sql=String(args[0]);
 if(sql.startsWith('update job_pages p set lease_expires_at') )return mode==='failed'?Promise.reject(Error('persistent heartbeat fixture')):new Promise(()=>{});
 if(mode==='context'&&sql.startsWith('select metrics,result_xml'))return hang();
 if(mode==='legacy-context'&&sql.startsWith('select metrics,result_xml'))return sql.includes('limit 1')?Promise.resolve({rows:[{result_xml:'legacy',metrics:{}}]}):hang();
 if(mode==='call-insert'&&sql.startsWith('insert into provider_calls'))return hang();
 return (query as any).apply(this,args);} as any;
 // A provider far slower than the lease; it stops only when the worker aborts the page.
 const provider=new FakeProvider(()=> 'success',60000);const transcribe=provider.transcribePage.bind(provider);provider.transcribePage=(...args)=>{stall();return transcribe(...args);};
 let signal:AbortSignal|undefined,abortedAt:number|undefined;const clock=virtualClock();const reference=new ReferenceRenderer();
 const renderer={render:(input:any,pageSignal:AbortSignal)=>{signal=pageSignal;pageSignal.addEventListener('abort',()=>{abortedAt=clock.now();},{once:true});return mode==='render'?hang():reference.render(input);}};
 try{
 const tick=new TranscriptionWorker(provider,renderer,undefined,clock).tick();
 assert.equal(await Promise.race([stalled.then(()=>'stalled'),tick.then(()=>'finished')]),'stalled',`${mode}: worker finished before reaching the stall`);
 // Virtual time stood still until now, so it measures from lease acquisition; between timers only microtasks run.
 while(!signal!.aborted&&clock.runNext())await new Promise(resolve=>setImmediate(resolve));
 // The worker must give up one heartbeat before the lease runs out, leaving that interval for the release writes.
 assert.ok(abortedAt!==undefined&&abortedAt<=leaseMs-heartbeatInterval(leaseMs),`${mode}: lease deadline exceeded (aborted at virtual ${abortedAt} ms of a ${leaseMs} ms lease)`);
 await tick;assert.notEqual((await (query as any).call(pool,'select state from job_pages where job_id=$1',[j.id])).rows[0].state,'running');}finally{pool.query=query;env.TRANSCRIPTION_LEASE_MS=lease;}
 }
});

test('worker upgrades legacy context once and then consumes checkpoint without replay',async()=>{
 const {lead,e,source}=await setup();const j=await ok(`ensembles/${e.id}/transcriptions`,'POST',{sourceObjects:[source.id,source.id,source.id]},lead.cookie);
 const provider=new FakeProvider();const transcribe=provider.transcribePage.bind(provider);const contexts:any[]=[];
 provider.transcribePage=async(i,c,o,signal)=>{contexts.push(c);const value=await transcribe(i,c,o,signal);value.uncertainties=Array.from({length:201},()=>({reason:'x'.repeat(600),part:'p'.repeat(600)}));return value;};
 const worker=new TranscriptionWorker(provider);await worker.tick();
 const metrics=(await pool.query('select metrics from job_pages where job_id=$1 and page_number=0',[j.id])).rows[0].metrics;assert.equal(metrics.uncertainties.length,200);assert.equal(metrics.uncertainties[0].reason.length,500);assert.equal(metrics.uncertainties[0].part.length,500);
 await pool.query("update job_pages set metrics=metrics-'contextState' where job_id=$1",[j.id]);await worker.tick();await worker.tick();
 assert.equal(contexts.length,3);assert.equal(contexts[1].length,1);assert.equal(contexts[1][0].contextState,undefined);assert.equal(contexts[2].length,1);assert.ok(contexts[2][0].contextState);assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');
});

test('transcription config returns authenticated upload limits',async()=>{
 const {lead}=await setup();const r=await fetch(`${base}/api/transcription/config`,{headers:{cookie:lead.cookie}});
 assert.equal(r.status,200,await r.clone().text());const config=await r.json();assert.ok(config.pdf>0);assert.ok(config.photo>0);assert.ok(config.pages>0);assert.equal(r.headers.get('cache-control'),'no-store');
});

test('worker statement timeout does not constrain admin/usage pool queries',async()=>{
 const {workerQueries}=await import('../server/db/index.server');
 assert.equal((await pool.query('show statement_timeout')).rows[0].statement_timeout,'30s');
 assert.equal((await workerQueries(()=>pool.query('show statement_timeout'))).rows[0].statement_timeout,'5s');
});

test('abort during provider insert closes a late running call as abandoned',{timeout:15000},async()=>{
 const {lead,e,source}=await setup();const j=await job(e.id,lead.cookie,source.id);const query=pool.query,timeout=env.TRANSCRIPTION_TIMEOUT_MS;
 let release!:()=>void,inserted!:Promise<any>;const provider=new FakeProvider();env.TRANSCRIPTION_TIMEOUT_MS=250;
 pool.query=function(this:typeof pool,...args:any[]){if(String(args[0]).startsWith('insert into provider_calls')){inserted=new Promise<void>(resolve=>release=resolve).then(()=>(query as any).apply(pool,args));return inserted;}return (query as any).apply(this,args);} as any;
 try{await new TranscriptionWorker(provider).tick();assert.ok(release);release();await inserted;
 for(let i=0;i<50;i++){const row=(await (query as any).call(pool,'select outcome,finished_at from provider_calls where job_id=$1',[j.id])).rows[0];if(row?.outcome==='abandoned'){assert.ok(row.finished_at);return;}await delay(20);}assert.fail('late insert remained running');
 }finally{pool.query=query;env.TRANSCRIPTION_TIMEOUT_MS=timeout;}
});


test('AICAP-31 five same-user jobs queue, global concurrency stays two, and every job finishes',async()=>{
 const {lead,e,source}=await setup();const active=[];
 for(let i=0;i<5;i++)active.push(await job(e.id,lead.cookie,source.id));
 const fake=new FakeProvider(()=> 'success',200);let running=0,peak=0;
 const provider={...fake,model:fake.model,promptVersion:fake.promptVersion,transcribePage:async(...args:Parameters<typeof fake.transcribePage>)=>{
  running++;peak=Math.max(peak,running);assert.ok(running<=2,'provider overlap exceeds global page capacity');
  try{return await fake.transcribePage(...args);}finally{running--;}
 }};
 const workers=Array.from({length:5},()=>new TranscriptionWorker(provider));
 for(let i=0;i<6;i++)await Promise.all(workers.map(w=>w.tick()));
 assert.equal(peak,2,'test must create real contention');
 for(const j of active)assert.equal((await view(e.id,lead.cookie,j.id)).state,'completed');
});
test('AICAP-31 cursor visits all 205 unimported jobs including identical timestamps',async()=>{
 const {lead,e,source}=await setup();const first=await job(e.id,lead.cookie,source.id);
 await pool.query(`insert into transcription_jobs(ensemble_id,user_id,started_by,request_key,request_hash,options,model,prompt_version,created_at) select $1,$2,$2,'history-'||n,'fixture','{}','fake','v1','2026-01-01T00:00:00.123456Z' from generate_series(1,204) n`,[e.id,lead.id]);
 const ids:string[]=[];let cursor:string|null=null;
 do{const page=await ok(`ensembles/${e.id}/transcriptions${cursor?'?cursor='+encodeURIComponent(cursor):''}`,'GET',undefined,lead.cookie);ids.push(...page.items.map((j:any)=>j.id));cursor=page.nextCursor;}while(cursor);
 assert.equal(ids.length,205);assert.equal(new Set(ids).size,205);assert.ok(ids.includes(first.id));
 const other=await account();assert.equal((await request(`ensembles/${e.id}/transcriptions`,'GET',undefined,other.cookie)).status,404);
 assert.equal((await request(`ensembles/${e.id}/transcriptions?cursor=garbage`,'GET',undefined,lead.cookie)).status,400);
});

test('AICAP-31 PDF, 50 MP photo, brute force and recipient floods log one redacted hit',async t=>{
 const {lead,e}=await setup();
 const {api}=await import('../server/http.server');
 const output=t.mock.method(console,'log',()=>{});
 const records=()=>output.mock.calls.flatMap(c=>{try{return [JSON.parse(String(c.arguments[0]))];}catch{return [];}}).filter(r=>r.event==='limit.hit');
 const hit=async(limit:string,value:number,scope:string,route:string,work:()=>Response|Promise<Response>,status:number)=>{
  const before=records().length;const r=await work();assert.equal(r.status,status,await r.clone().text());
  const added=records().slice(before);assert.equal(added.length,1);assert.equal(added[0].limit,limit);assert.equal(added[0].value,value);
  assert.equal(added[0].scope,scope);assert.equal(added[0].route,route);assert.doesNotMatch(JSON.stringify(added[0]),/test.com|example.test|203\.0\.113|private-token|Singer/);
 };
 await hit('source.pdf_bytes',sourceLimits.pdf,'server','/api/ensembles/:id/originals',()=>api.fetch(new Request(base+`/api/ensembles/${e.id}/originals`,{method:'POST',headers:{origin:base,cookie:lead.cookie,'content-length':String(sourceLimits.pdf+1)},body:'%PDF-'})),413);
 const huge=await sharp({create:{width:10000,height:5000,channels:3,background:'white'}}).png().toBuffer();
 await hit('source.pixels',40000000,'server','/api/ensembles/:id/originals',()=>upload(e.id,lead.cookie,huge),422);
 const victim=crypto.randomUUID()+'@test.com';
 for(let i=0;i<10;i++)assert.equal((await api.fetch(new Request(base+'/api/auth/sign-in/email',{method:'POST',headers:{origin:base,'content-type':'application/json','x-lightscore-socket-ip':'203.0.113.5'},body:JSON.stringify({email:victim,password:'wrong-password'})}))).status,401);
 await hit('auth.wrong_password',10,'user','/api/auth/sign-in/email',()=>api.fetch(new Request(base+'/api/auth/sign-in/email',{method:'POST',headers:{origin:base,'content-type':'application/json','x-lightscore-socket-ip':'203.0.113.5'},body:JSON.stringify({email:victim,password:'wrong-password'})})),429);
 // Better Auth's own rejection path, independent of our per-account guard.
 for(let i=0;i<5;i++)assert.equal((await api.fetch(new Request(base+'/api/auth/request-password-reset',{method:'POST',headers:{origin:base,'content-type':'application/json','x-lightscore-socket-ip':'203.0.113.6'},body:JSON.stringify({email:'missing@test.com'})}))).status,200);
 await hit('auth.network_reset_request',5,'ip','/api/auth/request-password-reset',()=>api.fetch(new Request(base+'/api/auth/request-password-reset',{method:'POST',headers:{origin:base,'content-type':'application/json','x-lightscore-socket-ip':'203.0.113.6'},body:JSON.stringify({email:'missing@test.com'})})),429);
 const body={email:'recipient@test.com',idempotencyKey:crypto.randomUUID()};
 await ok(`ensembles/${e.id}/invitations`,'POST',body,lead.cookie);
 await hit('invitation.recipient_minute',1,'ensemble','/api/ensembles/:id/invitations',()=>request(`ensembles/${e.id}/invitations`,'POST',{...body,idempotencyKey:crypto.randomUUID()},lead.cookie),429);
 const original=clock.now;let now=Date.now();clock.now=()=>new Date(now);
 try{
  for(let i=0;i<4;i++){now+=61000;await ok(`ensembles/${e.id}/invitations`,'POST',{...body,idempotencyKey:crypto.randomUUID()},lead.cookie);}
  now+=61000;await hit('invitation.recipient_day',5,'ensemble','/api/ensembles/:id/invitations',()=>request(`ensembles/${e.id}/invitations`,'POST',{...body,idempotencyKey:crypto.randomUUID()},lead.cookie),429);
 }finally{clock.now=original;output.mock.restore();}
});

// Fixture account creation is independent of the network-abuse scenarios below.
// A full run creates more than 60 accounts on loopback within one auth window.
async function resetFixtureNetwork() {
 const {createRateLimitKey,normalizeIP}=await import('@better-auth/core/utils/ip');
 for(const ip of ['127.0.0.1','::1'])for(const path of ['/sign-up/email','/sign-in/email','/verify-email-password'])
  await pool.query('delete from rate_limit where key=$1',[createRateLimitKey(normalizeIP(ip)!,path)]);
}

test('AICAP-31 fixture accounts reset exhausted normalized loopback buckets',async()=>{
 const {createRateLimitKey,normalizeIP}=await import('@better-auth/core/utils/ip');
 for(const ip of ['127.0.0.1','::1'])for(const [path,max] of [['/sign-up/email',60],['/sign-in/email',60],['/verify-email-password',100]] as const)
  await pool.query('insert into rate_limit(key,count,last_request) values($1,$2,$3) on conflict(key) do update set count=$2,last_request=$3',[createRateLimitKey(normalizeIP(ip)!,path),max,Date.now()]);
 assert.equal((await request('auth/sign-up/email','POST',{email:crypto.randomUUID()+'@test.com',name:'Fixture',password:'fixture-password-42'})).status,429);
 await resetFixtureNetwork();
 assert.ok((await account()).id);
});

test('AICAP-31 request, upload, mail and account guards emit exact redacted stdout records',{timeout:30000},async t=>{
 await resetFixtureNetwork();
 const {lead,e,source}=await setup();const outsider=await account();
 const {api}=await import('../server/http.server');
 const {createHash}=await import('node:crypto');
 const {createRateLimitKey}=await import('@better-auth/core/utils/ip');
 const {SignJWT}=await import('jose');
 const {withLimitRequest}=await import('../server/logger.server');
 const {allowAccountMail}=await import('../server/auth-guards.server');
 await (await import('../server/background.server')).flushBackground();
 const out=t.mock.method(console,'log',()=>{});
 const records=()=>out.mock.calls.flatMap(c=>{try{return [JSON.parse(String(c.arguments[0]))];}catch{return [];}});
 const exact=async(event:string,fields:Record<string,unknown>,work:()=>unknown|Promise<unknown>)=>{
  const before=records().length;await work();const added=records().slice(before).filter(r=>r.event===event);
  assert.equal(added.length,1,JSON.stringify(added));
  for(const [key,value] of Object.entries(fields))assert.equal(added[0][key],value,key);
  assert.doesNotMatch(JSON.stringify(added[0]),/test.com|example.test|198\.51|private-token|Singer/);
  return added[0];
 };
 const hit=(limit:string,scope:string,value:number,route:string,work:()=>unknown|Promise<unknown>)=>exact('limit.hit',{limit,scope,value,route},work);
 const status=async(r:Response|Promise<Response>,expected:number)=>{const response=await r;assert.equal(response.status,expected,await response.clone().text());};
 const req=(path:string,body:BodyInit,headers:Record<string,string>={},cookie=lead.cookie)=>api.fetch(new Request(base+'/api/'+path,{method:'POST',headers:{origin:base,cookie,'content-type':'application/json',...headers},body}));
 await hit('request.bytes','server',16384,'/api/ensembles',()=>status(req('ensembles','x'.repeat(16385)),413));
 await hit('score.bytes','server',env.SCORE_MAX_BYTES,'/api/ensembles/:id/pieces',()=>status(req(`ensembles/${e.id}/pieces`,'x',{'content-length':String(env.SCORE_MAX_BYTES+1)}),413));
 await exact('domain.denied',{route:'/api/ensembles/:id'},()=>status(request(`ensembles/${e.id}`,'PATCH',{name:'Denied'},outsider.cookie),404));
 const {uploadAdmission}=await import('../server/upload-admission.server');
 const slots=Array.from({length:4},()=>uploadAdmission.take(lead.id));
 try{for(const suffix of ['pieces','originals'])await hit('upload.concurrent','server',4,'/api/ensembles/:id/'+suffix,()=>status(req(`ensembles/${e.id}/${suffix}`,'x'),503));}
 finally{for(const slot of slots)if('release' in slot)slot.release();}
 // Streamed limits have no Content-Length and run through the real upload reader.
 for(const [name,bytes,prefix] of [['source.pdf_bytes',sourceLimits.pdf,'%PDF-'],['source.photo_bytes',sourceLimits.photo,'photo']] as const){
  const data=new Uint8Array(bytes+1);data.set(new TextEncoder().encode(prefix));
  await hit(name,'server',bytes,'/api/ensembles/:id/originals',()=>status(api.fetch(new Request(base+`/api/ensembles/${e.id}/originals`,{method:'POST',headers:{origin:base,cookie:lead.cookie},body:new ReadableStream({start(c){c.enqueue(data);c.close();}}),duplex:'half'} as RequestInit)),413));
 }
 const image=await sharp({create:{width:13,height:17,channels:3,background:'blue'}}).png().toBuffer();
 const used=Number((await pool.query("select coalesce(sum(size),0) bytes from stored_objects where ensemble_id=$1 and kind='original' and state='ready'",[e.id])).rows[0].bytes);
 const usage=await exact('storage.usage',{bytes:used+image.length},()=>status(upload(e.id,lead.cookie,image),201));
 assert.match(usage.ensemble,/^[a-f0-9]{64}$/);assert.equal(usage.ensemble,createHash('sha256').update(e.id).digest('hex'));assert.ok(!JSON.stringify(usage).includes(e.id));
 const seed=async(key:string,count:number)=>pool.query('insert into rate_limit(key,count,last_request) values($1,$2,$3) on conflict(key) do update set count=$2,last_request=$3',[key,count,Date.now()]);
 // Use the actual Better Auth storage key and handler. Trailing slashes must select
 // the very same custom rule as the library, including its configured value.
 for(const [path,name,max,method] of [['sign-in/email/','sign_in',60,'POST'],['sign-up/email/','sign_up',60,'POST'],['request-password-reset/','reset_request',5,'POST'],['send-verification-email/','verification_request',5,'POST'],['get-session/','default',100,'GET'],['change-password/','sensitive',3,'POST']] as const){
  const ip='198.51.100.202',key=createRateLimitKey(ip,'/'+path.replace(/\/+$/,''));await seed(key,max);
  await hit('auth.network_'+name,'ip',max,'/api/auth/'+path,()=>status(api.fetch(new Request(base+'/api/auth/'+path,{method,headers:{origin:base,'content-type':'application/json','x-lightscore-socket-ip':ip},...(method==='POST'?{body:JSON.stringify({email:crypto.randomUUID()+'@test.com',password:'incorrect-password',name:'Singer'})}:{})})),429));
  await pool.query('delete from rate_limit where key=$1',[key]);
 }
 const email=crypto.randomUUID()+'@test.com';const mailKey='account-mail:'+createHash('sha256').update(email).digest('hex')+':reset';
 for(const [suffix,count,name,scope,max] of [[':day',100,'recipient_day','user',100],[':interval',1,'recipient_minute','user',1],[':ip:'+createHash('sha256').update('internal').digest('hex'),2,'requester_day','ip',2]] as const){
  await seed(mailKey+suffix,count);
  await hit('account_mail.'+name,scope,max,'/api/auth/request-password-reset',()=>withLimitRequest('/api/auth/request-password-reset',async()=>assert.equal(await allowAccountMail(email,'reset'),false)));
  await pool.query('delete from rate_limit where key=$1',[mailKey+suffix]);
 }
 // Two simultaneous confirmations can both pass the read at four failures;
 // the atomic increment rejects the sixth failure through the second call site.
 await seed('account-password:'+lead.id,4);
 await hit('account.delete_password','user',5,'/api/account',async()=>{
  const codes=await Promise.all([request('account','DELETE',{password:'wrong'},lead.cookie),request('account','DELETE',{password:'wrong'},lead.cookie)]);
  assert.deepEqual(codes.map(r=>r.status).sort(),[401,429]);
 });
 await seed('account-password:'+lead.id,5);
 await hit('account.delete_password','user',5,'/api/account',()=>status(request('account','DELETE',{password:'wrong'},lead.cookie),429));
 await hit('input.password','server',128,'/api/auth/sign-up/email',()=>status(req('auth/sign-up/email',JSON.stringify({email:crypto.randomUUID()+'@test.com',name:'Singer',password:'x'.repeat(129)}),{'x-lightscore-socket-ip':'198.51.100.204'}),400));
 const token=await new SignJWT({email:lead.email}).setProtectedHeader({alg:'HS256'}).setExpirationTime('1h').sign(new TextEncoder().encode(env.BETTER_AUTH_SECRET));
 const ip='198.51.100.203';await seed('verify-password:'+lead.id+':'+ip,5);
 await hit('auth.verify_password','user',5,'/api/auth/verify-email-password',()=>status(req('auth/verify-email-password',JSON.stringify({token,password:'wrong'}),{'x-lightscore-socket-ip':ip}),401));
 const expired=await new SignJWT({email:lead.email}).setProtectedHeader({alg:'HS256'}).setExpirationTime(1).sign(new TextEncoder().encode(env.BETTER_AUTH_SECRET));
 await hit('auth.verification_expiry','user',3600,'/api/auth/verify-email-password',()=>status(req('auth/verify-email-password',JSON.stringify({token:expired,password:'wrong'}),{'x-lightscore-socket-ip':ip}),400));
 await hit('input.password','server',128,'/api/auth/verify-email-password',()=>status(req('auth/verify-email-password',JSON.stringify({token,password:'x'.repeat(129)}),{'x-lightscore-socket-ip':ip}),422));
 const {createJob}=await import('../server/transcription.server');
 await hit('transcription.pages','server',60,'unknown',()=>assert.rejects(createJob(lead.id,e.id,crypto.randomUUID(),Array(61).fill(source.id),{}),{code:'page_limit'}));
 const {PDFDocument}=await import('pdf-lib');const pdf=await PDFDocument.create();for(let i=0;i<61;i++)pdf.addPage([20,20]);
 const pdfBytes=Buffer.from(await pdf.save());
 await hit('transcription.pages','server',60,'/api/ensembles/:id/originals',()=>status(upload(e.id,lead.cookie,pdfBytes),422));
 // Expired invitation belongs to the signed-in recipient and still has a valid hash.
 const inviteToken='private-token',recipient=await account();
 await pool.query("insert into invitations(ensemble_id,email,inviter_id,token_hash,expires_at) values($1,$2,$3,$4,now()-interval '1 second')",[e.id,recipient.email,lead.id,createHash('sha256').update(inviteToken).digest('hex')]);
 await hit('invitation.expiry','ensemble',1209600,'/api/invitations/:id/accept',()=>status(request('invitations/'+inviteToken+'/accept','POST',{},recipient.cookie),409));
 out.mock.restore();
});

test('AICAP-31 worker, render and preview guards emit exact stdout records',{timeout:30000},async t=>{
 await resetFixtureNetwork();
 const {lead,e,source}=await setup();
 const {BoundedPageRenderer}=await import('../server/page-renderer.server');const {Readable}=await import('node:stream');
 const {validateScore}=await import('../server/score-validation.server');
 const {previewAdmission}=await import('../server/page-preview.server');
 const out=t.mock.method(console,'log',()=>{});
 const records=()=>out.mock.calls.flatMap(c=>{try{return [JSON.parse(String(c.arguments[0]))];}catch{return [];}}).filter(r=>r.event==='limit.hit');
 const hit=async(limit:string,value:number,route:string,work:()=>unknown|Promise<unknown>)=>{
  const before=records().length;await work();const added=records().slice(before);
  assert.equal(added.length,1,JSON.stringify(added));assert.deepEqual(added[0],{timestamp:added[0].timestamp,level:'warn',event:'limit.hit',limit,scope:'server',value,route});
 };
 const render=(data:Buffer)=>new BoundedPageRenderer({get:async()=>Readable.from([data])}).render({objectKey:'unused',contentType:'image/png',sourcePage:1,pageIndex:0},new AbortController().signal);
 await hit('render.source_bytes',52428800,'unknown',()=>assert.rejects(render(Buffer.alloc(52428801)),{reason:'invalid_output'}));
 const huge=await sharp({create:{width:10000,height:5000,channels:3,background:'white'}}).png().toBuffer();
 await hit('render.pixels',40000000,'unknown',()=>assert.rejects(render(huge),{reason:'render_failed',retryable:false}));
 const before=records().length;await assert.rejects(render(Buffer.from('unsupported pixel format')),{reason:'render_failed'});assert.equal(records().length,before,'ordinary render failures are not pixel hits');
 const {api}=await import('../server/http.server');
 let deep:any={};for(let i=0;i<65;i++)deep={child:deep};
 await hit('score.nesting',64,'unknown',()=>assert.rejects(validateScore(JSON.stringify(deep),'score'),{code:'nesting_limit'}));
 await hit('score.xml_nesting',100,'unknown',()=>assert.rejects(validateScore('<score-partwise><part>'+ '<x>'.repeat(257)+'<note/>'+'</x>'.repeat(257)+'</part></score-partwise>','musicxml'),{code:'invalid_score'}));
 await hit('score.nesting',64,'/api/ensembles/:id',async()=>assert.equal((await api.fetch(new Request(base+`/api/ensembles/${e.id}`,{method:'PATCH',headers:{origin:base,cookie:lead.cookie,'content-type':'application/json'},body:JSON.stringify(deep)}))).status,422));
 const pending=Array.from({length:10},()=>validateScore('{}','score').catch(()=>{}));
 await hit('score.validation_queue',8,'unknown',()=>assert.rejects(validateScore('{}','score'),{code:'validation_busy'}));await Promise.all(pending);
 const slots=await Promise.all([previewAdmission.take(lead.id,new AbortController().signal),previewAdmission.take(lead.id,new AbortController().signal)]);
 try{
  const path=`ensembles/${e.id}/originals/${source.id}/pages/1`,route='/api/ensembles/:id/originals/:id/pages/:id';
  const take=previewAdmission.take.bind(previewAdmission);let arrivals=0;
  const observe=t.mock.method(previewAdmission,'take',(...args:Parameters<typeof take>)=>{arrivals++;return take(...args);});
  const waiting=Array.from({length:4},()=>request(path,'GET',undefined,lead.cookie));
  // Observe all four real requests waiting before exhausting the waiting capacity.
  for(let i=0;i<100 && arrivals<4;i++)await delay(10);
  assert.equal(arrivals,4,'four requests reached real admission');
  await hit('preview.waiting',4,route,async()=>assert.equal((await request(path,'GET',undefined,lead.cookie)).status,503));
  const start=records().length;for(const r of await Promise.all(waiting))assert.equal(r.status,503);
  const added=records().slice(start);assert.equal(added.length,4);for(const r of added)assert.deepEqual(r,{timestamp:r.timestamp,level:'warn',event:'limit.hit',limit:'preview.concurrent',scope:'server',value:2,route});
 }finally{for(const slot of slots)slot.release();out.mock.restore();}
});

test('AICAP-31 password evaluation and registration guards log actual rejection fields',async t=>{
 await resetFixtureNetwork();
 const {lead}=await setup(),{api}=await import('../server/http.server'),{createHash}=await import('node:crypto');
 await (await import('../server/background.server')).flushBackground();
 const out=t.mock.method(console,'log',()=>{});
 const records=()=>out.mock.calls.map(c=>JSON.parse(String(c.arguments[0]))).filter(r=>r.event==='limit.hit');
 const attempt=(ip:string,email=lead.email)=>api.fetch(new Request(base+'/api/auth/sign-in/email',{method:'POST',headers:{origin:base,'content-type':'application/json','x-lightscore-socket-ip':ip},body:JSON.stringify({email,password:'wrong-password'})}));
 let before=records().length;
 const concurrent=await Promise.all(Array.from({length:8},()=>attempt('198.51.100.210')));
 const denied=concurrent.filter(r=>r.status===429).length;assert.ok(denied>0);
 const verify=(hits:any[],limit:string,value:number,route:string)=>{for(const r of hits)assert.deepEqual(r,{timestamp:r.timestamp,level:'warn',event:'limit.hit',limit,scope:'user',value,route});};
 let hits=records().slice(before);assert.equal(hits.length,denied);verify(hits,'auth.password_concurrent',1,'/api/auth/sign-in/email');
 const digest=createHash('sha256').update(lead.email).digest('hex');
 for(let i=0;i<8;i++)await pool.query('insert into rate_limit(key,count,last_request) values($1,1,$2)',['email:'+digest+':/api/auth/sign-in/email:198.51.100.'+(220+i),Date.now()]);
 before=records().length;
 const failed=await Promise.all(Array.from({length:8},(_,i)=>attempt('198.51.100.'+(220+i))));
 hits=records().slice(before);assert.ok(hits.length>0);assert.equal(hits.length,failed.filter(r=>r.status===429).length);verify(hits,'auth.failed_password_concurrent',4,'/api/auth/sign-in/email');
 const email=crypto.randomUUID()+'@test.com';
 await pool.query('insert into rate_limit(key,count,last_request) values($1,100,$2)',['email:'+createHash('sha256').update(email).digest('hex')+':/api/auth/sign-up/email',Date.now()]);
 before=records().length;
 assert.equal((await api.fetch(new Request(base+'/api/auth/sign-up/email',{method:'POST',headers:{origin:base,'content-type':'application/json','x-lightscore-socket-ip':'198.51.100.230'},body:JSON.stringify({email,password:'fixture-password',name:'Singer'})}))).status,429);
 hits=records().slice(before);assert.equal(hits.length,1);verify(hits,'auth.registration_account',100,'/api/auth/sign-up/email');
 out.mock.restore();
});

const engineStub=new URL('./fixtures/fake-scaneval.mjs',import.meta.url).pathname;
const engineRenderer={render:async(input:any)=>({...input,raster:png})};
/** A job of two photos, filed while the engine is switched on, and a worker whose engine is the stub. */
async function engineJob(){const s=await setup();env.TRANSCRIPTION_ENGINE='scaneval';try{const j=await ok(`ensembles/${s.e.id}/transcriptions`,'POST',{sourceObjects:[s.source.id,s.source.id]},s.lead.cookie);return {...s,j};}finally{env.TRANSCRIPTION_ENGINE='pages';}}
const engineWorker=(mode:string)=>new EngineWorker(new ScanevalEngine([process.execPath,engineStub,mode],500),engineRenderer);
const engineRow=async(id:string)=>(await pool.query('select * from transcription_jobs where id=$1',[id])).rows[0];
const engineCalls=async(id:string)=>(await pool.query('select attempt,outcome,error_kind,estimated_cost::text::numeric::float as cost,model,prompt_version from provider_calls where job_id=$1 order by started_at',[id])).rows;
const engineState=async(id:string)=>(await pool.query('select state,attempts,failure_reason,lease_owner from job_pages where job_id=$1 order by page_number',[id])).rows;
async function until(check:()=>Promise<boolean>){for(let i=0;i<400;i++){if(await check())return;await delay(25);}assert.fail('condition not reached');}

test('engine: a job is read once as a whole, stored byte for byte, priced and importable; page workers leave it alone',async()=>{
 const {lead,e,j}=await engineJob();const row=await engineRow(j.id);assert.equal(row.model,scanevalIdentity.model);assert.equal(row.prompt_version,scanevalIdentity.promptVersion);
 assert.equal(await new TranscriptionWorker().tick(),false);
 let direct='';const engine=new ScanevalEngine([process.execPath,engineStub,'ok']);const recognize=engine.recognize.bind(engine);engine.recognize=async(input,signal)=>{assert.equal(input.pages.length,2);assert.equal(input.kind,'photo');const r=await recognize(input,signal);direct=await (await import('node:fs/promises')).readFile(input.dir+'/job/prediction.sung.musicxml','utf8');return r;};
 assert.equal(await new EngineWorker(engine,engineRenderer).tick(),true);
 const done=await view(e.id,lead.cookie,j.id);assert.equal(done.state,'completed');assert.deepEqual(done.pages.map((p:any)=>p.state),['completed','completed']);
 const stored=await engineRow(j.id);assert.equal(stored.result_xml,direct);assert.equal(stored.provenance.engine.version,scanevalIdentity.promptVersion);assert.equal(stored.metrics.estimatedCost,0.21);
 assert.deepEqual(await engineCalls(j.id),[{attempt:1,outcome:'completed',error_kind:null,cost:0.21,model:scanevalIdentity.model,prompt_version:scanevalIdentity.promptVersion}]);
 const report=await ok(`ensembles/${e.id}/transcriptions/${j.id}/report`,'GET',undefined,lead.cookie);assert.equal(report.validation.structurallyValid,true);
 assert.equal(report.engine.secondReading,'ok');assert.equal(report.engine.failedSystems,0);assert.deepEqual(report.engine.places.uncertain,[{measure:1,parts:[0],code:'rhythm'}]);assert.deepEqual(Object.keys(report.engine).sort(),['failedSystems','places','secondReading','syllablesMissing']);
 const comparison=()=>ok(`ensembles/${e.id}/transcriptions/${j.id}/comparison`,'GET',undefined,lead.cookie),before=await comparison();assert.match(before.printed,/>plain</);assert.deepEqual(before.systems[0].of,[0]);
 const piece=await ok(`ensembles/${e.id}/transcriptions/${j.id}/import`,'POST',{},lead.cookie);assert.equal(piece.ensembleId,e.id);
 // The song leads back to its scan, which stays as it was; the song itself does not carry the comparison along.
 assert.equal(piece.scanId,j.id);assert.equal((await ok(`ensembles/${e.id}/pieces`,'GET',undefined,lead.cookie))[0].scanId,j.id);assert.deepEqual(await comparison(),{...before,songRevision:0});
 const carried=JSON.parse((await import('node:zlib')).gunzipSync(Buffer.from((await pool.query('select provenance from music_pieces where id=$1',[piece.id])).rows[0].provenance.sidecar.data,'base64')).toString());assert.equal(carried.engine.version,scanevalIdentity.promptVersion);assert.equal('compare' in carried.engine,false);
 assert.equal((await request(`ensembles/${e.id}/transcriptions/unknown/comparison`,'GET',undefined,lead.cookie)).status,404);
 const stranger=await setup();assert.equal((await request(`ensembles/${e.id}/transcriptions/${j.id}/comparison`,'GET',undefined,stranger.lead.cookie)).status,404);
 assert.equal((await import('node:fs')).readdirSync('.transcription-tmp').filter(n=>n.startsWith('engine-')).length,0);
 assert.equal(await engineWorker('ok').tick(),false);
});
test('engine: corrections lie beside the reading, go into the song, and into a song that is there already',async()=>{
 const {lead,e,j}=await engineJob();await engineWorker('ok').tick();const path=`ensembles/${e.id}/transcriptions/${j.id}`,get=(p:string)=>request(path+p,'GET',undefined,lead.cookie);
 const read=(await engineRow(j.id)).result_xml,comparison=async()=>(await get('/comparison')).json();
 const first=await comparison();assert.deepEqual(first.edits,{revision:0,cells:[],settled:[]});assert.equal(first.songRevision,null);assert.deepEqual(first.readings,[{measure:0,part:0,notes:[['2','C4'],['2','D4']]}]);
 const cell=(...notes:object[])=>({measure:0,part:0,staff:'1',voice:'1',notes}),save=(change:object)=>request(path+'/edits','POST',{cells:[],settled:[],unsettled:[],...change},lead.cookie);
 // Looked at: nothing reads differently, so there is nothing new for the song.
 assert.deepEqual(await (await save({settled:[0]})).json(),{revision:0});assert.equal(await (await get('/result')).text(),read);
 assert.deepEqual(await (await save({cells:[cell({from:0,length:'2',pitches:['E4']},{from:null,length:'2',pitches:['F#4']})]})).json(),{revision:1});
 const corrected=await (await get('/result')).text();assert.match(corrected,/<step>E<[^]*<step>F<[^]*<alter>1</);assert.doesNotMatch(corrected,/<step>C</);
 assert.equal(await (await get('/result?read=1')).text(),read);assert.equal((await engineRow(j.id)).result_xml,read);assert.match((await comparison()).printed,/<step>C</);
 for(const change of [{cells:[cell({from:0,length:'5'})]},{cells:[cell({from:0,pitches:['H4']})]},{cells:[{...cell({from:0}),more:1}]},{settled:[-1]}])assert.equal((await save(change)).status,400);
 const stranger=await setup();assert.equal((await request(path+'/edits','POST',{cells:[],settled:[],unsettled:[]},stranger.lead.cookie)).status,404);assert.equal((await request(path+'/update-song','POST',{},lead.cookie)).status,404);
 const piece=await ok(path+'/import','POST',{},lead.cookie),body=async(version:number)=>(await request(`ensembles/${e.id}/pieces/${piece.id}/versions/${version}`,'GET',undefined,lead.cookie)).text();
 assert.equal((await comparison()).songRevision,1);assert.match(await body(1),/<step>E</);
 // Later: back to what was read. The song follows only when asked to, as a version of its own.
 assert.deepEqual(await (await save({cells:[cell()],unsettled:[0]})).json(),{revision:2});assert.deepEqual((await comparison()).edits,{revision:2,cells:[],settled:[]});assert.equal((await comparison()).songRevision,1);
 const updated=await ok(path+'/update-song','POST',{},lead.cookie);assert.equal(updated.id,piece.id);assert.equal(updated.versionNo,2);assert.match(await body(2),/<step>C</);assert.equal((await comparison()).songRevision,2);
 assert.equal((await ok(path+'/update-song','POST',{},lead.cookie)).versionNo,2);
 // Another file meanwhile: the scan does not push it aside.
 await ok(`ensembles/${e.id}/pieces/${piece.id}/versions`,'POST',{expectedRevision:updated.revision,idempotencyKey:crypto.randomUUID(),content:{format:'musicxml',body:corrected}},lead.cookie);
 await save({cells:[cell({from:0,pitches:['G4']})]});const refused=await request(path+'/update-song','POST',{},lead.cookie);assert.equal(refused.status,409);assert.equal((await refused.json()).code,'song_changed');
 // Pages read one by one have nothing to compare, so nothing to correct either.
 const plain=await setup(),old=await ok(`ensembles/${plain.e.id}/transcriptions`,'POST',{sourceObjects:[plain.source.id]},plain.lead.cookie);assert.equal((await request(`ensembles/${plain.e.id}/transcriptions/${old.id}/edits`,'POST',{cells:[],settled:[1],unsettled:[]},plain.lead.cookie)).status,409);
});
test('engine: failures keep their cost, only a passing failure is tried again, and once',async()=>{
 const auth=await engineJob();await engineWorker('error:auth').tick();
 assert.equal((await engineRow(auth.j.id)).failure_reason,'provider_account_error');assert.deepEqual((await engineCalls(auth.j.id)).map(c=>[c.outcome,c.error_kind,c.cost]),[['failed','provider_account_error',0.03]]);
 const bad=await engineJob();await engineWorker('bad-music').tick();const failed=await engineRow(bad.j.id);assert.equal(failed.state,'failed');assert.equal(failed.failure_reason,'invalid_output');assert.equal(failed.result_xml,null);assert.equal((await engineCalls(bad.j.id))[0].cost,0.21);
 const flaky=await engineJob();const again=async(mode:string)=>{await pool.query("update job_pages set next_attempt_at=now() where job_id=$1",[flaky.j.id]);return engineWorker(mode).tick();};
 await again('error:failed');assert.deepEqual((await engineState(flaky.j.id)).map(p=>p.state),['queued','queued']);assert.equal(await engineWorker('ok').tick(),false,'waits before the next try');
 await again('error:failed');assert.equal((await engineRow(flaky.j.id)).state,'failed');assert.equal((await engineCalls(flaky.j.id)).length,2);
 env.TRANSCRIPTION_ENGINE='scaneval';try{await ok(`ensembles/${flaky.e.id}/transcriptions/${flaky.j.id}/retry`,'POST',{},flaky.lead.cookie);}finally{env.TRANSCRIPTION_ENGINE='pages';}
 assert.equal(await engineWorker('ok').tick(),true);assert.equal((await engineRow(flaky.j.id)).state,'completed');
});
test('engine: cancel, emergency stop, shutdown and the time limit stop the process and book what it cost',async()=>{
 const running=async(id:string)=>until(async()=>(await engineCalls(id)).some(c=>c.outcome==='running'));
 const lease=env.TRANSCRIPTION_LEASE_MS,limit=env.TRANSCRIPTION_ENGINE_TIMEOUT_MS;env.TRANSCRIPTION_LEASE_MS=5000;
 try{
 const a=await engineJob();const cancelled=engineWorker('hang').tick();await running(a.j.id);await delay(600);await ok(`ensembles/${a.e.id}/transcriptions/${a.j.id}/cancel`,'POST',{},a.lead.cookie);await cancelled;
 assert.equal((await engineRow(a.j.id)).state,'cancelled');assert.equal((await engineCalls(a.j.id))[0].cost,0.07);
 const b=await engineJob();const stopped=engineWorker('hang').tick();await running(b.j.id);await delay(600);env.TRANSCRIPTION_EMERGENCY_STOP='1';try{await stopped;}finally{env.TRANSCRIPTION_EMERGENCY_STOP='0';}
 assert.deepEqual((await engineState(b.j.id)).map(p=>[p.state,p.attempts,p.failure_reason]),[['queued',0,'emergency_stop'],['queued',0,'emergency_stop']]);
 const worker=engineWorker('hang'),shut=worker.tick();await until(async()=>(await engineCalls(b.j.id)).length===2);await delay(600);worker.stop();await shut;
 assert.deepEqual((await engineState(b.j.id)).map(p=>[p.state,p.failure_reason]),[['queued','shutdown_requeue'],['queued','shutdown_requeue']]);
 env.TRANSCRIPTION_ENGINE_TIMEOUT_MS=800;await engineWorker('hang').tick();
 const timed=await engineRow(b.j.id);assert.equal(timed.state,'failed');assert.equal(timed.failure_reason,'provider_timeout');assert.deepEqual((await engineCalls(b.j.id)).map(c=>c.cost),[0.07,0.07,0.07]);
 }finally{env.TRANSCRIPTION_LEASE_MS=lease;env.TRANSCRIPTION_ENGINE_TIMEOUT_MS=limit;}
});
test('engine: how much has been read reaches the job and the list, and starts afresh with another try',async()=>{
 const {lead,e,j}=await engineJob(),lease=env.TRANSCRIPTION_LEASE_MS;env.TRANSCRIPTION_LEASE_MS=5000;
 const read=async()=>[(await view(e.id,lead.cookie,j.id)).read,(await ok(`ensembles/${e.id}/transcriptions`,'GET',undefined,lead.cookie)).items.find((i:any)=>i.id===j.id).read];
 try{
 assert.deepEqual(await read(),[null,null]);
 const first=engineWorker('hang:0.5'),run=first.tick();await until(async()=>(await read())[0]===0.5);assert.deepEqual(await read(),[0.5,0.5]);
 first.stop();await run;
 const second=engineWorker('hang'),again=second.tick();await until(async()=>(await engineCalls(j.id)).length===2);assert.deepEqual(await read(),[null,null]);
 second.stop();await again;
 }finally{env.TRANSCRIPTION_LEASE_MS=lease;}
});
test('engine: a job lost to an expired lease goes to one other worker and the late result is dropped',async()=>{
 const {j}=await engineJob();let release!:()=>void,entered!:()=>void;const ready=new Promise<void>(r=>entered=r),gate=new Promise<void>(r=>release=r);
 const slow={...scanevalIdentity,recognize:async()=>{entered();await gate;return {musicxml:'<late/>',costUsd:0.5,summary:{}};}};
 const first=new EngineWorker(slow,engineRenderer).tick();await ready;assert.equal(await engineWorker('ok').tick(),false,'leased as a whole');
 await pool.query("update job_pages set lease_expires_at=now()-interval '1 second' where job_id=$1",[j.id]);
 assert.equal(await engineWorker('ok').tick(),true);release();await first;
 const row=await engineRow(j.id);assert.equal(row.state,'completed');assert.match(row.result_xml,/>sung</);assert.equal((await engineCalls(j.id)).length,2);
});
test('engine: jobs nobody can read any more end with a reason',async()=>{
 const {j}=await engineJob();await pool.query("update transcription_jobs set created_at=now()-interval '1 day' where id=$1",[j.id]);
 await engineWorker('ok').recoverAssembly();assert.equal((await engineRow(j.id)).state,'queued','its own worker is there');
 await new TranscriptionWorker().recoverAssembly();assert.equal((await engineRow(j.id)).failure_reason,'model_unavailable');
});
