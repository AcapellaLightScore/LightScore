import { logLimitHit } from './logger.server';
import { optionalTitle } from '../src/api/title';
import { registerTranscriptionUi } from './transcription-ui.server';
import type { Hono } from 'hono';
import { Readable } from 'node:stream';
import { z } from 'zod';
import { pool } from './db/index.server';
import { authorize, DomainError } from './domain.server';
import { sourceLimits,uploadOriginal } from './originals.server';
import { storage } from './storage.server';
import { uploadAdmission as slots } from './upload-admission.server';
import { env } from './env.server';
import { editsInput } from './transcription-edits.server';
import { createJob,jobView,jobResult,jobReport,jobComparison,saveEdits,cancelJob,retryJob,processingPaused } from './transcription.server';
export function registerTranscriptionRoutes(app:Hono<{Variables:{user:{id:string;email:string;name:string}}}>) {
 registerTranscriptionUi(app);
 app.get('/transcription/config',c=>{c.header('Cache-Control','no-store');return c.json({pdf:sourceLimits.pdf,photo:sourceLimits.photo,pages:sourceLimits.pages});});
 app.post('/ensembles/:ensemble/originals',async c=>{
 const slot=slots.take(c.get('user').id);if('code' in slot){logLimitHit('upload.concurrent','server',env.SCORE_UPLOAD_GLOBAL_MAX);return c.json({code:'upload_busy'},slot.code);}
 try{await authorize(pool,c.get('user').id,c.req.param('ensemble'),'transcribe');const length=Number(c.req.header('content-length'));if(Number.isFinite(length)&&length>0){if(length>sourceLimits.pdf){logLimitHit('source.pdf_bytes','server',sourceLimits.pdf);throw new DomainError('body_too_large',413);}}
 if(!c.req.raw.body)throw new DomainError('empty_source',422);const result=await uploadOriginal(c.get('user').id,c.req.param('ensemble'),c.req.raw.body,c.req.header('x-original-filename')??'original');return c.json({id:result.id,contentType:result.content_type,size:result.size,sha256:result.sha256,pages:result.provenance.pages},201);}finally{slot.release();}
 });
 app.get('/ensembles/:ensemble/originals/:object',async c=>{
 const e=c.req.param('ensemble'),u=c.get('user').id;
 try{await authorize(pool,u,e,'transcribe');}catch{throw new DomainError('not_found',404);}
 const s=(await pool.query("select * from stored_objects where id=$1 and ensemble_id=$2 and kind='original' and state='ready'",[c.req.param('object'),e])).rows[0];if(!s)throw new DomainError('not_found',404);
 if(c.req.query('signed')==='1')return c.redirect(await storage().signedGet(s.object_key,60,s.original_filename??'original'));
 const stream=await storage().get(s.object_key);return new Response(Readable.toWeb(stream) as ReadableStream,{headers:{'Content-Type':'application/octet-stream','Content-Disposition':`attachment; filename*=UTF-8''${encodeURIComponent(s.original_filename??'original')}`,'X-Content-Type-Options':'nosniff','Content-Length':String(s.size),'Cache-Control':'no-store','Content-Security-Policy':"sandbox; default-src 'none'"}});
 });
 app.post('/ensembles/:ensemble/transcriptions',async c=>{
 const body=z.object({sourceObjects:z.array(z.string().min(1)).min(1).max(60),options:z.object({language:z.enum(['de','en','la','other']).optional(),title:optionalTitle.optional()}).default({})}).strict().parse(await c.req.json());
 const key=z.string().min(1).max(200).parse(c.req.header('idempotency-key'));
 const job=await createJob(c.get('user').id,c.req.param('ensemble'),key,body.sourceObjects,body.options);return c.json({id:job.id,state:job.state,stage:await processingPaused()?'processing_paused':job.state},201);
 });
 app.get('/ensembles/:ensemble/transcriptions/:job',async c=>c.json(await jobView(c.get('user').id,c.req.param('ensemble'),c.req.param('job'))));
 app.get('/ensembles/:ensemble/transcriptions/:job/result',async c=>{const xml=await jobResult(c.get('user').id,c.req.param('ensemble'),c.req.param('job'),c.req.query('read')==='1');return c.body(xml,200,{'Content-Type':'application/octet-stream','Content-Disposition':'attachment; filename="transcription.musicxml"','Content-Security-Policy':"sandbox; default-src 'none'",'X-Content-Type-Options':'nosniff','Cache-Control':'no-store'});});
 app.get('/ensembles/:ensemble/transcriptions/:job/report',async c=>{c.header('Cache-Control','no-store');c.header('Content-Disposition','attachment; filename="transcription-report.json"');return c.json(await jobReport(c.get('user').id,c.req.param('ensemble'),c.req.param('job')));});
 app.get('/ensembles/:ensemble/transcriptions/:job/comparison',async c=>{c.header('Cache-Control','no-store');return c.json(await jobComparison(c.get('user').id,c.req.param('ensemble'),c.req.param('job')));});
 app.post('/ensembles/:ensemble/transcriptions/:job/edits',async c=>c.json(await saveEdits(c.get('user').id,c.req.param('ensemble'),c.req.param('job'),editsInput.parse(await c.req.json()))));
 app.post('/ensembles/:ensemble/transcriptions/:job/cancel',async c=>{await cancelJob(c.get('user').id,c.req.param('ensemble'),c.req.param('job'));return c.json({state:'cancelled'});});
 app.post('/ensembles/:ensemble/transcriptions/:job/retry',async c=>c.json(await retryJob(c.get('user').id,c.req.param('ensemble'),c.req.param('job'))));
}
