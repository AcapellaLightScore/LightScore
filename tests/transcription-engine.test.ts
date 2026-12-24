// @vitest-environment node
import { afterAll,beforeAll,expect,test,vi } from 'vitest';
import { existsSync,mkdtempSync,readFileSync,rmSync,writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import type * as Engine from '../server/transcription-engine.server';
const stub=fileURLToPath(new URL('./fixtures/fake-scaneval.mjs',import.meta.url));
const base={NODE_ENV:'test',DATABASE_URL:'postgres://127.0.0.1/app',BETTER_AUTH_URL:'http://localhost:3000',TRUSTED_ORIGINS:'http://localhost:3000',BETTER_AUTH_SECRET:'unit-fixture-value-of-at-least-32-characters'};
let root:string,engine:typeof Engine;
beforeAll(async()=>{root=mkdtempSync(join(tmpdir(),'engine-test-'));for(const [k,v] of Object.entries({...base,OPENAI_API_KEY:'fixture-key',S3_SECRET_ACCESS_KEY:'must-not-leak'}))vi.stubEnv(k,v);engine=await import('../server/transcription-engine.server');});
afterAll(()=>{vi.unstubAllEnvs();rmSync(root,{recursive:true,force:true});});
function run(mode:string,o:{kind?:'photo'|'pdf';signal?:AbortSignal;grace?:number}={}){
 const dir=mkdtempSync(join(root,'job-')),pages=[1,2].map(n=>{const f=join(dir,`page-00${n}.png`);writeFileSync(f,'x'.repeat(n));return f;});
 return {dir,done:new engine.ScanevalEngine([process.execPath,stub,mode],o.grace).recognize({dir,pages,kind:o.kind??'photo'},o.signal??new AbortController().signal)};
}
async function ready(dir:string){for(let i=0;i<200&&!existsSync(join(dir,'job/ready'));i++)await new Promise(r=>setTimeout(r,25));}
test('the engine gets the rendered pages in order and only the variables it needs; its file comes back byte for byte',async()=>{
 for(const [kind,flag] of [['photo','--photos'],['pdf','--pdf-pages']] as const){
 const {dir,done}=run('ok',{kind}),result=await done;
 expect(result.musicxml).toBe(readFileSync(join(dir,'job/prediction.sung.musicxml'),'utf8'));expect(result.musicxml).toContain('>sung<');expect(result.costUsd).toBe(0.21);
 const seen=JSON.parse(readFileSync(join(dir,'job/seen.json'),'utf8'));
 expect(seen.flag).toBe(flag);expect(seen.pages).toEqual([['page-001.png',1],['page-002.png',2]]);
 expect(seen.env).toContain('OPENAI_API_KEY');expect(seen.env.filter((k:string)=>/S3|DATABASE|AUTH/.test(k))).toEqual([]);
 expect(result.summary).toMatchObject({version:'harness-v37',complete:true,uncertain:[{first:0,last:0,part:0,code:'disagree'}]});expect(JSON.stringify({...result.summary,compare:null})).not.toMatch(/private|\//);
 }
});
test('where the measures lie is passed on; places nobody can read never fail a scan that is paid for',async()=>{
 const good=await run('ok').done;expect(good.summary.places).toMatchObject({lines:[0],sung:[0],uncertain:[{measure:1,parts:[0],code:'rhythm'}]});expect((good.summary.places as {printed:{shape:unknown[]}[]}).printed[0].shape).toHaveLength(6);
 const odd=await run('odd-places').done;expect(odd.musicxml).toBe(good.musicxml);expect(odd.summary.places).toBeNull();
});
test('what the comparison needs is passed on: the notes as printed and the divided voices; anything odd only costs the comparison',async()=>{
 const good=await run('ok').done,compare=good.summary.compare as Engine.EngineComparison;
 expect(compare).toMatchObject({divided:null,lines:[],systems:[{page:1,numbers:['0'],of:[0],notes:[[[[0,.3]]]]}]});expect(compare.printed).toContain('>plain<');expect(compare.systems[0].staves[0]).toHaveLength(5);
 const divided=(await run('divided').done).summary.compare as Engine.EngineComparison;expect(divided.divided).toContain('>split<');expect(divided.lines).toMatchObject([{part:0,extra:true},{part:0,extra:false}]);
 for(const mode of ['odd-compare','odd-places','printed-outside']){const odd=await run(mode).done;expect(odd.musicxml,mode).toBe(good.musicxml);expect(odd.summary.compare,mode).toBeNull();}
});
test('every kind of failure has a reason, a retry decision and its cost',async()=>{
 for(const [kind,reason,retryable] of [['photo_rejected','render_failed',false],['no_score','invalid_output',false],['unreadable','invalid_output',false],['auth','provider_account_error',false],['deadline','provider_timeout',false],['setup','infrastructure_error',false],['failed','infrastructure_error',true],['something_new','infrastructure_error',true]] as const)
  await expect(run('error:'+kind).done,kind).rejects.toMatchObject({reason,retryable,costUsd:0.03});
 await expect(run('crash').done).rejects.toMatchObject({reason:'infrastructure_error',retryable:false,costUsd:undefined});
 await expect(run('outside').done).rejects.toMatchObject({reason:'invalid_output',costUsd:0.21});
 await expect(new engine.ScanevalEngine([join(root,'missing')]).recognize({dir:root,pages:[],kind:'pdf'},new AbortController().signal)).rejects.toMatchObject({reason:'infrastructure_error',retryable:false,costUsd:0});
});
test('the share read is passed on once it grows; an odd note is no news',async()=>{
 const watch=async(mode:string)=>{const dir=mkdtempSync(join(root,'job-')),stop=new AbortController(),seen:number[]=[];
 const done=new engine.ScanevalEngine([process.execPath,stub,mode],10000,20).recognize({dir,pages:[stub],kind:'photo'},stop.signal,share=>seen.push(share)).catch(()=>{});return {dir,stop,seen,done,note:join(dir,'job/progress.json')};};
 const a=await watch('hang:0.25');await vi.waitFor(()=>expect(a.seen).toEqual([0.25]),{timeout:5000});
 for(const text of ['{','{"read":2}','{"read":"x"}','{"read":0.1}']){writeFileSync(a.note,text);await new Promise(r=>setTimeout(r,60));}
 expect(a.seen).toEqual([0.25]);writeFileSync(a.note,'{"read":0.5}');await vi.waitFor(()=>expect(a.seen).toEqual([0.25,0.5]),{timeout:5000});
 a.stop.abort();await a.done;writeFileSync(a.note,'{"read":0.9}');await new Promise(r=>setTimeout(r,60));expect(a.seen).toEqual([0.25,0.5]);
});
test('stopping is polite first, so the cost is known, and forced after the grace period',async()=>{
 const polite=new AbortController(),a=run('hang',{signal:polite.signal});await ready(a.dir);polite.abort();await expect(a.done).rejects.toMatchObject({reason:'provider_timeout',costUsd:0.07});
 const forced=new AbortController(),b=run('deaf',{signal:forced.signal,grace:100});await ready(b.dir);forced.abort();await expect(b.done).rejects.toMatchObject({reason:'provider_timeout',costUsd:undefined});
});
test('the name jobs are filed under is the one in eval/scan, and result.json has the fields read here',()=>{
 const python=(f:string)=>readFileSync(fileURLToPath(new URL('../eval/scan/scaneval/'+f,import.meta.url)),'utf8');
 expect(python('runners/harness.py').match(/^HARNESS_VERSION = "([^"]+)"/m)?.[1]).toBe(engine.scanevalIdentity.promptVersion);
 expect(python('api.py').match(/^MODELS = \{"openai": "([^"]+)"/m)?.[1]).toBe(engine.scanevalIdentity.model);
 const result=python('api.py').match(/class Result:([\s\S]*?)def to_json/)![1];
 for(const field of Object.keys(engine.engineReport.shape))expect(result,field).toMatch(new RegExp(`^    ${field}: `,'m'));
});
test('the engine is off by default and refuses the no-network provider',async()=>{
 const {parseEnv}=await import('../server/env.server');
 expect(parseEnv(base).TRANSCRIPTION_ENGINE).toBe('pages');
 expect(parseEnv({...base,TRANSCRIPTION_ENGINE:'scaneval'}).TRANSCRIPTION_ENGINE).toBe('scaneval');
 expect(()=>parseEnv({...base,TRANSCRIPTION_ENGINE:'scaneval',TRANSCRIPTION_PROVIDER:'fake'})).toThrow(/paid/);
});
