import { spawn } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import { isAbsolute,join,relative,resolve } from 'node:path';
import { z } from 'zod';
import { env } from './env.server';
import { logProviderError } from './logger.server';
import { ProviderError,type FailureReason } from './transcription-provider.server';

/** What a job is filed under; the page provider and the job engine both have one. */
export type TranscriptionIdentity={model:string;promptVersion:string;promptSha256?:string};
export type EngineInput={/** Private staging folder of this job; the caller removes it. */dir:string;/** Rendered pages, in order. */pages:string[];kind:'photo'|'pdf'};
export type EngineResult={musicxml:string;costUsd:number;/** Compact, for the job's provenance: no paths, no provider messages. */summary:Record<string,unknown>};
/** Reads a whole job at once, next to TranscriptionProvider, which reads page by page. */
export interface TranscriptionEngine extends TranscriptionIdentity {/** onRead: the share of the score that has been read (0..1), whenever it has grown. */recognize(input:EngineInput,signal:AbortSignal,onRead?:(share:number)=>void):Promise<EngineResult>;}
/** A failure that may have cost money: costUsd is undefined when nobody knows. */
export class EngineError extends ProviderError {constructor(reason:FailureReason,retryable=false,public costUsd?:number,public summary?:Record<string,unknown>){super(reason,retryable);}}

/** Kept equal to eval/scan (HARNESS_VERSION, MODELS['openai']) by tests/transcription-engine.test.ts. */
export const scanevalIdentity:TranscriptionIdentity={model:'gpt-6.1-terra',promptVersion:'harness-v38'};

const spot=z.object({first:z.number().nullable(),last:z.number().nullable(),part:z.number().nullable(),split_parts:z.array(z.number()).default([]),code:z.string().default('')});
/** Goes round a measure or one staff of it, in fractions of the original page: top left, middle, right, bottom right, middle, left. */
const shape=z.array(z.tuple([z.number().min(0).max(1),z.number().min(0).max(1)])).length(6);
/** Where the measures lie on the originals (eval/scan, places.py): for people who check a result. It never decides whether a scan succeeded. */
export const enginePlaces=z.object({
 printed:z.array(z.object({page:z.number().int().positive().nullable(),shape:shape.nullable(),staves:z.array(shape.nullable()).max(64)})).max(3000),
 lines:z.array(z.number().int().nonnegative().nullable()).max(64),
 sung:z.array(z.number().int().nonnegative().nullable()).max(10000),
 uncertain:z.array(z.object({measure:z.number().int().positive(),parts:z.array(z.number().int().nonnegative()).max(64),code:z.string().max(40)})).max(5000),
});
export type EnginePlaces=z.infer<typeof enginePlaces>;
/** How to lay the original and the notes as printed beside each other (eval/scan, compare.py), one entry per printed system. Like the places, it never decides whether a scan succeeded. */
const laid=z.array(z.tuple([z.number(),z.number(),z.number(),z.number()])).max(2000);
export const engineCompare=z.array(z.object({
 page:z.number().int().positive().nullable(),numbers:z.array(z.string().max(20)).max(500),
 widths:z.array(z.number().nonnegative()).max(500).default([]),staves:z.array(laid).max(64).default([]),of:z.array(z.number().int().nonnegative().nullable()).max(64).default([]),
 notes:z.array(z.array(z.array(z.tuple([z.number(),z.number()])).max(500)).max(500)).max(64).default([]),
})).max(2000);
/** A whole measure of a printed part in another reading: [length, pitches] per note, to choose from. */
export const engineReadings=z.array(z.object({measure:z.number().int().nonnegative(),part:z.number().int().nonnegative(),notes:z.array(z.tuple([z.string().max(8),z.string().max(80)])).max(200)})).max(5000);
/** What the comparison needs besides the original pages: the notes as printed, and with divided voices as lines of their own (null: nothing divides). */
export type EngineComparison={systems:z.infer<typeof engineCompare>;printed:string;divided:string|null;/** Per line of the divided notes: the part of the printed ones it comes from. */lines:{part:number;extra:boolean}[];/** What else was read at uncertain places (eval/scan, readings.py). */readings:z.infer<typeof engineReadings>};
/** The fields of eval/scan's result.json this server relies on (scaneval/api.py, Result). */
export const engineReport=z.object({
 ok:z.boolean(),musicxml:z.string().nullable(),split_musicxml:z.string().nullable(),sung_musicxml:z.string().nullable(),
 error_kind:z.string().nullable(),cost_usd:z.number().nonnegative().finite(),seconds:z.number(),version:z.string(),complete:z.boolean(),
 second_reading:z.string(),uncertain:z.array(spot),rejected:z.array(z.number()),split_parts:z.array(z.object({part:z.number().int().nonnegative(),extra:z.boolean()})).catch([]).default([]),failed_systems:z.array(z.unknown()),sung_unresolved:z.number(),places:enginePlaces.nullable().catch(null).default(null),compare:engineCompare.catch([]).default([]),readings:engineReadings.catch([]).default([]),
});
type EngineReport=z.infer<typeof engineReport>;
/** error_kind → failure reason, and whether another try can help. Texts of their own for photos follow with the photo gate. */
const failures:Record<string,[FailureReason,boolean]>={photo_rejected:['render_failed',false],no_score:['invalid_output',false],unreadable:['invalid_output',false],auth:['provider_account_error',false],cancelled:['provider_timeout',true],deadline:['provider_timeout',false],setup:['infrastructure_error',false],failed:['infrastructure_error',true]};
const summarize=(r:EngineReport)=>({version:r.version,seconds:r.seconds,costUsd:r.cost_usd,complete:r.complete,secondReading:r.second_reading.split(':')[0],uncertain:r.uncertain,rejectedPhotos:r.rejected,failedSystems:r.failed_systems.length,syllablesMissing:r.sung_unresolved,places:r.sung_musicxml?r.places:null});

const progressNote=z.object({read:z.number().min(0).max(1)});

/** Runs `scaneval recognize` (eval/scan) as a process of its own. It gets rendered pages only, never an upload, and only the variables named here. */
export class ScanevalEngine implements TranscriptionEngine {
 readonly model=scanevalIdentity.model;readonly promptVersion=scanevalIdentity.promptVersion;
 constructor(private command:string[]=[env.SCANEVAL_BIN],private graceMs=10000,private watchMs=1000){}
 async recognize(input:EngineInput,signal:AbortSignal,onRead?:(share:number)=>void):Promise<EngineResult>{
 const out=resolve(input.dir,'job');
 const child=spawn(this.command[0],[...this.command.slice(1),'recognize',input.kind==='pdf'?'--pdf-pages':'--photos',...input.pages.map(p=>resolve(p)),'--out',out],{
  detached:true,stdio:'ignore',env:{PATH:process.env.PATH??'/usr/bin:/bin',HOME:process.env.HOME??input.dir,TMPDIR:resolve(input.dir),...(process.env.SCANEVAL_HOMR?{SCANEVAL_HOMR:process.env.SCANEVAL_HOMR}:{}),...(env.OPENAI_API_KEY?{OPENAI_API_KEY:env.OPENAI_API_KEY}:{})}});
 const kill=(name:NodeJS.Signals)=>{if(child.pid)try{process.kill(-child.pid,name);}catch(error){if((error as NodeJS.ErrnoException).code!=='ESRCH')throw error;}};
 // A polite stop first: the engine then writes down what the job has cost. Its helpers end with the group.
 let force:ReturnType<typeof setTimeout>|undefined;
 const stop=()=>{if(child.pid)try{process.kill(child.pid,'SIGTERM');}catch{/* gone already */}force=setTimeout(()=>kill('SIGKILL'),this.graceMs);};
 signal.addEventListener('abort',stop,{once:true});if(signal.aborted)stop();
 // The engine notes in its folder how much it has read; a note that is missing or odd only means no news.
 let read=0;
 const watch=onRead&&setInterval(()=>{void readFile(join(out,'progress.json'),'utf8').then(text=>{const next=progressNote.parse(JSON.parse(text)).read;if(next>read){read=next;onRead(next);}}).catch(()=>{});},this.watchMs);
 try{await new Promise<void>((done,failed)=>{child.once('error',failed);child.once('close',()=>done());});}
 catch{logProviderError('engine_not_started');throw new EngineError('infrastructure_error',false,0);}
 finally{clearInterval(watch);signal.removeEventListener('abort',stop);clearTimeout(force);kill('SIGKILL');}
 const text=await readFile(join(out,'result.json'),'utf8').catch(()=>undefined);
 let report:EngineReport;
 try{report=engineReport.parse(JSON.parse(text??''));}catch{if(!signal.aborted)logProviderError('engine_no_result');throw new EngineError(signal.aborted?'provider_timeout':'infrastructure_error',signal.aborted);}
 const summary=summarize(report);
 if(!report.ok){const [reason,retryable]=failures[report.error_kind??'']??failures.failed;if(!signal.aborted)logProviderError('engine_'+(report.error_kind??'failed'));throw new EngineError(reason,retryable,report.cost_usd,summary);}
 // Only files the engine wrote into its own folder.
 const own=async(file:string|null)=>{const inside=file?relative(out,resolve(file)):'';return file&&!inside.startsWith('..')&&!isAbsolute(inside)?readFile(file,'utf8').catch(()=>null):null;};
 // As sung is what the app plays; the other two only if that step failed.
 const musicxml=await own(report.sung_musicxml??report.split_musicxml??report.musicxml);
 if(musicxml===null)throw new EngineError('invalid_output',false,report.cost_usd,summary);
 const printed=report.compare.length&&summary.places?await own(report.musicxml):null;
 const compare:EngineComparison|null=printed===null?null:{systems:report.compare,printed,divided:report.split_parts.length?await own(report.split_musicxml):null,lines:report.split_parts,readings:report.readings};
 return {musicxml,costUsd:report.cost_usd,summary:{...summary,compare}};
 }
}
