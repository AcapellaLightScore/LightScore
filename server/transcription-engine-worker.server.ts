import { randomUUID } from 'node:crypto';
import { mkdir,mkdtemp,rm,writeFile } from 'node:fs/promises';
import { pool,workerQueries } from './db/index.server';
import { authorize,DomainError,transaction } from './domain.server';
import { env } from './env.server';
import { heartbeatInterval,heartbeatStale,systemClock,withinAbort,type LeaseClock } from './lease-deadline';
import { logError,logLimitHit } from './logger.server';
import { BoundedPageRenderer } from './page-renderer.server';
import { validateMusicOffThread } from './assembly-worker.server';
import { validateScore } from './score-validation.server';
import { EngineError,ScanevalEngine,type EngineResult,type TranscriptionEngine } from './transcription-engine.server';
import { ProviderError,type PageRenderer } from './transcription-provider.server';
import { emit,failUnclaimed,processingPaused,refreshMetrics } from './transcription.server';

/** Long side of a page for the engine: the size it was measured with, not the 3500 px of the page provider. */
const ENGINE_PAGE_EDGE=4400;
/** A finished reading that costs money is not repeated often: one automatic retry. */
const ENGINE_ATTEMPTS=2;
/**
 * Jobs for a TranscriptionEngine: one lease covers all pages of a job, one engine run reads them, one
 * provider_calls row (filed under the first page) carries its cost. Used instead of TranscriptionWorker
 * when TRANSCRIPTION_ENGINE=scaneval; both take only jobs filed under their own model and version.
 */
export class EngineWorker {
 private stopping=false;
 private active=new Set<AbortController>();
 constructor(private engine:TranscriptionEngine=new ScanevalEngine(),private renderer:PageRenderer=new BoundedPageRenderer(undefined,ENGINE_PAGE_EDGE),private clock:LeaseClock=systemClock){}
 stop(){this.stopping=true;for(const controller of this.active)controller.abort();}
 recoverAssembly(){return failUnclaimed(this.engine.model,this.engine.promptVersion);}
 async tick():Promise<boolean>{return workerQueries(()=>this.tickWork());}
 private async claim(token:string){
 return transaction(async db=>{
 await db.query('select pg_advisory_xact_lock(17031504)');
 if((await db.query("select count(distinct lease_owner)::int as n from job_pages where state='running' and lease_expires_at>now()")).rows[0].n>=env.TRANSCRIPTION_WORKER_CONCURRENCY)return;
 const job=(await db.query(`select j.* from transcription_jobs j where j.model=$1 and j.prompt_version=$2 and j.state in ('queued','running')
  and exists(select 1 from job_pages p where p.job_id=j.id and p.state in ('queued','running'))
  and not exists(select 1 from job_pages p where p.job_id=j.id and (p.state='running' and p.lease_expires_at>now() or p.state='queued' and p.next_attempt_at>now()))
  order by j.created_at for update of j skip locked limit 1`,[this.engine.model,this.engine.promptVersion])).rows[0];
 if(!job||this.stopping)return;
 await db.query("update provider_calls set outcome='abandoned',error_kind='lease_expired',finished_at=now(),usage=coalesce(usage,'{}') || jsonb_build_object('usage_unknown',true) where job_id=$1 and outcome='running'",[job.id]);
 const pages=(await db.query('select p.*,s.object_key,s.content_type from job_pages p join stored_objects s on s.id=p.object_id where p.job_id=$1 order by p.page_number for update of p',[job.id])).rows;
 const attempt=Math.max(...pages.map(p=>p.attempts))+1;
 if(attempt>env.TRANSCRIPTION_MAX_ATTEMPTS){await db.query("update job_pages set state='failed',failure_reason='abandoned',lease_owner=null,lease_expires_at=null where job_id=$1",[job.id]);await db.query("update transcription_jobs set state='failed',failure_reason='abandoned' where id=$1",[job.id]);return {job,abandoned:true as const};}
 await db.query("update job_pages set state='running',lease_owner=$2,lease_expires_at=now()+$3*interval '1 millisecond',attempts=$4 where job_id=$1",[job.id,token,env.TRANSCRIPTION_LEASE_MS,attempt]);
 await db.query("update transcription_jobs set state='running',attempts=attempts+1,provenance=provenance-'read' where id=$1",[job.id]);
 return {job,pages,attempt,abandoned:false as const};
 });
 }
 private async tickWork():Promise<boolean>{
 if(this.stopping||await processingPaused())return false;
 const token=randomUUID(),claimed=await this.claim(token);if(!claimed)return false;
 const {job}=claimed;if(claimed.abandoned){await emit(job.ensemble_id,job.id);return true;}
 const {pages,attempt}=claimed;await emit(job.ensemble_id,job.id);
 const abort=new AbortController();this.active.add(abort);if(this.stopping)abort.abort();
 let timedOut=false,paused=false,heartbeatBusy=false,lastHeartbeat=this.clock.now(),lastControl=0;
 const timeout=this.clock.setTimeout(()=>{timedOut=true;logLimitHit('transcription.engine_timeout','server',env.TRANSCRIPTION_ENGINE_TIMEOUT_MS);abort.abort();},env.TRANSCRIPTION_ENGINE_TIMEOUT_MS);
 // The page worker's heartbeat, for all pages of the job at once.
 const heartbeat=this.clock.setInterval(()=>{void (async()=>{
 if(heartbeatStale(this.clock.now(),lastHeartbeat,env.TRANSCRIPTION_LEASE_MS)){abort.abort();return;}
 if(heartbeatBusy)return;heartbeatBusy=true;
 try{
 const r=await pool.query("update job_pages p set lease_expires_at=now()+$3*interval '1 millisecond' from transcription_jobs j where p.job_id=$1 and p.lease_owner=$2 and p.state='running' and p.lease_expires_at>now() and j.id=p.job_id and j.state='running' returning p.id",[job.id,token,env.TRANSCRIPTION_LEASE_MS]);
 if(!r.rowCount){abort.abort();return;}lastHeartbeat=this.clock.now();
 if(this.clock.now()-lastControl>=Math.max(5000,env.TRANSCRIPTION_LEASE_MS/2)){lastControl=this.clock.now();if(await processingPaused()){paused=true;abort.abort();}}
 }catch(error){logError('transcription.heartbeat',error);if(this.clock.now()-lastHeartbeat>=env.TRANSCRIPTION_LEASE_MS-heartbeatInterval(env.TRANSCRIPTION_LEASE_MS))abort.abort();}finally{heartbeatBusy=false;}
 })();},heartbeatInterval(env.TRANSCRIPTION_LEASE_MS));
 const allowed=()=>withinAbort(abort.signal,()=>authorize(pool,job.started_by,job.ensemble_id,'transcribe')).catch(error=>{if(error instanceof DomainError&&[403,404].includes(error.status))throw new ProviderError('permission_revoked');throw error;});
 let dir:string|undefined,result:EngineResult|undefined,failure:ProviderError|undefined,validation:Awaited<ReturnType<typeof validateMusicOffThread>>|undefined;
 try{
 await allowed();
 await mkdir('.transcription-tmp',{recursive:true,mode:0o700});dir=await mkdtemp('.transcription-tmp/engine-');
 const files:string[]=[];
 for(const page of pages){
 const rendered=await withinAbort(abort.signal,()=>this.renderer.render({objectKey:page.object_key,contentType:page.content_type,sourcePage:page.source_page,pageIndex:page.page_number},abort.signal));
 if(!rendered.raster)throw new ProviderError('render_failed');
 const file=`${dir}/page-${String(page.page_number+1).padStart(3,'0')}.png`;await writeFile(file,rendered.raster,{mode:0o600,flag:'wx'});files.push(file);
 }
 await allowed();paused=await withinAbort(abort.signal,processingPaused);
 if(!paused){
 await pool.query('insert into provider_calls(job_id,page_id,attempt,lease_owner,model,prompt_version,prompt_sha256) values($1,$2,$3,$4,$5,$6,$7)',[job.id,pages[0].id,attempt,token,this.engine.model,this.engine.promptVersion,this.engine.promptSha256??null]);
 try{result=await this.engine.recognize({dir,pages:files,kind:pages[0].content_type==='application/pdf'?'pdf':'photo'},abort.signal,share=>void this.noteRead(job,token,share));await this.closeCall(token,'completed',result.costUsd);}
 catch(error){await this.closeCall(token,'failed',error instanceof EngineError?error.costUsd:undefined,error instanceof ProviderError?error.reason:'infrastructure_error');throw error;}
 await validateScore(result.musicxml,'musicxml');
 validation=await validateMusicOffThread(result.musicxml);
 if(!validation.structurallyValid)throw new EngineError('invalid_output',false,result.costUsd,result.summary);
 }
 }catch(error){
 if(!(error instanceof ProviderError)&&!(error instanceof DomainError)&&!abort.signal.aborted)logError('transcription.engine',error);
 failure=error instanceof ProviderError?error:error instanceof DomainError&&!['validation_busy','validation_timeout'].includes(error.code)?new ProviderError('invalid_output'):new ProviderError(abort.signal.aborted?'provider_timeout':'infrastructure_error',true);
 }finally{
 this.clock.clearTimeout(timeout);this.clock.clearInterval(heartbeat);this.active.delete(abort);
 if(dir)await rm(dir,{recursive:true,force:true}).catch(error=>logError('transcription.engine_cleanup',error));
 }
 // Our own time limit: another try would run into it again, at the same price.
 if(timedOut&&failure)failure=new EngineError('provider_timeout',false,failure instanceof EngineError?failure.costUsd:undefined);
 if(failure&&this.stopping)paused=true;
 await this.finish(job.id,token,attempt,{result:failure?undefined:result,failure,validation,paused:paused&&(!result||!!failure)});
 await refreshMetrics(job.id);await emit(job.ensemble_id,job.id);return true;
 }
 /** Shows how far the reading is, only while this worker still holds the job. Trouble here never costs the paid run. */
 private async noteRead(job:{id:string;ensemble_id:string},token:string,share:number){
 try{
 const r=await pool.query("update transcription_jobs j set provenance=coalesce(provenance,'{}') || jsonb_build_object('read',$3::float8) where id=$1 and state='running' and coalesce((provenance->>'read')::float8,0)<$3 and exists(select 1 from job_pages p where p.job_id=j.id and p.lease_owner=$2 and p.state='running')",[job.id,token,share]);
 if(r.rowCount)await emit(job.ensemble_id,job.id);
 }catch(error){logError('transcription.engine_progress',error);}
 }
 private closeCall(token:string,outcome:'completed'|'failed',cost:number|undefined,reason?:string){
 return pool.query('update provider_calls set finished_at=now(),outcome=$2,estimated_cost=$3,error_kind=$4,usage=$5 where lease_owner=$1',[token,outcome,cost??null,reason??null,{engine:true,usage_unknown:cost===undefined}]);
 }
 /** Writes the outcome only while this worker still holds the job. */
 private async finish(id:string,token:string,attempt:number,o:{result?:EngineResult;failure?:ProviderError;validation?:unknown;paused:boolean}){
 await transaction(async db=>{
 const job=(await db.query('select state,started_by,ensemble_id from transcription_jobs where id=$1 for update',[id])).rows[0];
 const held=(await db.query("select count(*)::int as n from job_pages where job_id=$1 and lease_owner=$2 and state='running'",[id,token])).rows[0].n;
 if(!job||job.state!=='running'||!held)return;
 const release='lease_owner=null,lease_expires_at=null where job_id=$1 and lease_owner=$2';
 if(o.paused){await db.query(`update job_pages set state='queued',attempts=greatest(0,attempts-1),failure_reason=$3,${release}`,[id,token,this.stopping?'shutdown_requeue':'emergency_stop']);return;}
 let failure=o.failure;
 if(!failure)try{await authorize(db,job.started_by,job.ensemble_id,'transcribe');}catch(error){if(!(error instanceof DomainError)||![403,404].includes(error.status))throw error;failure=new ProviderError('permission_revoked');}
 const summary=o.result?.summary??(failure instanceof EngineError?failure.summary:undefined);
 if(summary)await db.query("update transcription_jobs set provenance=coalesce(provenance,'{}') || $2::jsonb where id=$1",[id,JSON.stringify({engine:summary})]);
 if(failure||!o.result){
 const retry=!!failure?.retryable&&attempt<Math.min(ENGINE_ATTEMPTS,env.TRANSCRIPTION_MAX_ATTEMPTS),reason=failure?.reason??'infrastructure_error';
 await db.query(`update job_pages set state=$3,failure_reason=$4,next_attempt_at=now()+$5*interval '1 millisecond',${release}`,[id,token,retry?'queued':'failed',reason,Math.min(60000,1000*2**attempt)]);
 if(!retry)await db.query("update transcription_jobs set state='failed',failure_reason=$2 where id=$1",[id,reason]);
 return;
 }
 await db.query(`update job_pages set state='completed',failure_reason=null,${release}`,[id,token]);
 await db.query("update transcription_jobs set state='completed',failure_reason=null,result_xml=$2,provenance=coalesce(provenance,'{}') || $3::jsonb where id=$1",[id,o.result.musicxml,JSON.stringify({measures:[],validation:o.validation})]);
 });
 }
}
