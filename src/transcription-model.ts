import { tr, type Lang } from './i18n';
import type { MeasureSource, ValidationReport } from './score-validation';
export interface JobPage {page_number:number;source_page:number;state:string;object_id:string;content_type:string;original_filename?:string;failure_reason?:string}
export interface TranscriptionJob {created_at?:string;id:string;state:string;stage:string;failure_reason?:string;imported_piece_id?:string;options?:{title?:string};/** Share read so far (0..1), from an engine that reads all pages at once. */read?:number|null;pages:JobPage[]}
export function reorderPhotos<T>(items:readonly T[],from:number,to:number):T[] {
 const result=[...items];if(from<0||to<0||from>=items.length||to>=items.length)return result;
 const [item]=result.splice(from,1);result.splice(to,0,item);return result;
}
export function jobPresentation(job:TranscriptionJob,language?:Lang) {
 const say=(key:string,values={})=>tr(key,values,language);
 const running=job.pages.find(p=>p.state==='running'),together=job.pages.length>1&&job.pages.every(p=>p.state==='running');
 const key=job.imported_piece_id?'imported':job.stage==='processing_paused'?'paused':['uploading','assembling','validating'].includes(job.stage)?job.stage:job.state==='completed'?'ready':job.state==='failed'?'failed':job.state==='cancelled'?'cancelled':running&&(job.read??0)>=1?'validating':together?'readingAll':running?'reading':job.pages.length&&job.pages.every(p=>['completed','skipped'].includes(p.state))?'assembling':'queued';
 return {text:say(key,{reason:say(job.failure_reason??'infrastructure_error'),n:(running?.page_number??0)+1,total:job.pages.length}),segments:job.pages.map(p=>p.state==='completed'?'completed':p.state==='skipped'?'skipped':p.state==='running'?'running':['failed','cancelled'].includes(p.state)?'failed':'queued')};
}
/**
 * How far a scan has grown. `found` (0..1): what has been read, line of music by line of music. Nothing of it is
 * firm yet: it is still being read ('reading'), looked through ('checking'), or waits for someone's yes ('ready').
 */
export interface Growth {found:number;mood:'waiting'|'reading'|'checking'|'resting'|'stopped'|'ready'|'kept';pages:string[]}
export function growthOf(job:TranscriptionJob):Growth {
 const pages=jobPresentation(job).segments,total=Math.max(1,pages.length);
 if(job.imported_piece_id||job.state==='completed')return {found:1,mood:job.imported_piece_id?'kept':'ready',pages};
 const byPage=pages.filter(s=>s==='completed'||s==='skipped').length/total;
 // Waiting for another try, what the last one had read counts no more.
 const found=pages.includes('queued')?byPage:Math.max(byPage,job.read??0);
 if(['failed','cancelled'].includes(job.state))return {found,mood:'stopped',pages};
 if(job.stage==='processing_paused')return {found,mood:'resting',pages};
 return {found,mood:found>=1?'checking':found||pages.includes('running')?'reading':'waiting',pages};
}
/** Round a measure or one staff of it, in fractions of the original page: top left, middle, right, bottom right, middle, left. */
export type Shape=[number,number][];
export interface Place {/** From 1. */page:number|null;shape:Shape|null;/** Per printed staff. */staves:(Shape|null)[]}
export interface ScanReport {
 measures:MeasureSource[];validation:ValidationReport|null;
 /** Only from an engine that reads the whole score at once. */
 engine?:{failedSystems:number;syllablesMissing:number;secondReading:string;places:{printed:Place[];/** Printed staff per part of the result. */lines:(number|null)[];/** Printed measure per measure as sung. */sung:(number|null)[];uncertain:{measure:number;parts:number[];code:string}[]}|null}|null;
}
/** lines: the parts of the result it is about, by index; endMeasure: the last of several measures in a row. */
export interface ReviewItem {kind:'warning'|'uncertainty';measure?:number;endMeasure?:number;part?:string;lines?:number[];page?:number;code:string;message?:string}
const uncertainReasons:Record<string,string>={unread:'uncertainUnread',rhythm:'uncertainRhythm',grace:'uncertainNotes',sign:'uncertainSign',not_normal:'uncertainImage',whole_page:'uncertainImage'};
/** What the two readings could not agree on; the same doubt in neighbouring measures is one place to look at. */
function doubts(engine:ScanReport['engine']):ReviewItem[] {
 const out:ReviewItem[]=[],last=new Map<string,ReviewItem>();
 for(const u of [...engine?.places?.uncertain??[]].sort((a,b)=>a.measure-b.measure)){
  const code=uncertainReasons[u.code]??'uncertainNotes',key=code+'|'+u.parts.join(),before=last.get(key);
  if(before&&before.endMeasure!+1>=u.measure){before.endMeasure=Math.max(before.endMeasure!,u.measure);continue;}
  const item:ReviewItem={kind:'uncertainty',code,measure:u.measure,endMeasure:u.measure,lines:u.parts,page:engine!.places!.printed[engine!.places!.sung[u.measure-1]??-1]?.page??undefined};
  last.set(key,item);out.push(item);
 }
 return out;
}
/** The same finding in several parts of one measure is one place to look at. partIds: the parts of the result in order. */
function together(items:ReviewItem[],partIds:string[]):ReviewItem[] {
 const out:ReviewItem[]=[];
 for(const item of items){
  const line=item.part===undefined?-1:partIds.indexOf(item.part);
  if(line<0){out.push(item);continue;}
  const same=item.measure===undefined?undefined:out.find(o=>o.lines&&o.code===item.code&&o.measure===item.measure&&o.page===item.page);
  if(!same)out.push({...item,lines:[line]});else if(!same.lines!.includes(line))same.lines!.push(line);
 }
 return out;
}
export function reviewItems(report:ScanReport,partIds:string[]=[]):ReviewItem[] {
 // A short first or last measure is how most choral pieces begin and end; an engine with a second reading reports real doubts itself.
 const warnings=(report.validation?.warnings??[]).filter(w=>w.code!=='skipped_page'&&!(report.engine&&w.code==='pickup_or_final_measure')).map(w=>({kind:'warning' as const,code:w.code,part:w.part,measure:w.measure,page:w.source?.page??report.measures.find(s=>w.measure!==undefined&&s.measure<=w.measure&&(s.endMeasure??s.measure)>=w.measure&&(!w.part||s.part===w.part))?.page}));
 const uncertainties=(report.validation?.uncertainties??[]).filter((u):u is Record<string,unknown>=>!!u&&typeof u==='object').map(u=>{
 const page=typeof u.page==='number'?u.page:undefined,part=typeof u.part==='string'?u.part:undefined;
 const localNumber=Number(u.measure);
 const source=report.measures.find(s=>(page===undefined||s.page===page)&&(!part||s.part===part)&&(u.measure===undefined||s.localMeasure===String(u.measure)||(s.localMeasureEnd!==undefined&&localNumber>=Number(s.localMeasure)&&localNumber<=Number(s.localMeasureEnd))));
 const measure=source?source.measure+(source.endMeasure!==undefined&&Number.isFinite(localNumber)?Math.min(source.endMeasure-source.measure,Math.max(0,localNumber-Number(source.localMeasure))):0):undefined;
 return {kind:'uncertainty' as const,code:'reviewPassage',measure,part:source?.part??part,page:source?.page??page,message:typeof u.reason==='string'?u.reason:typeof u.message==='string'?u.message:undefined};
 });return [...together(warnings,partIds),...uncertainties,...doubts(report.engine)];
}
/** A printed measure (from 0) with everything there is to say about it; parts as printed, null: all of them. */
export interface PrintedStop {measure:number;parts:number[]|null;items:ReviewItem[]}
/** Repeats are printed once, and doubts of neighbouring voices belong to one look: one stop per printed measure. */
export function printedStops(report:ScanReport,items:ReviewItem[]):PrintedStop[] {
 const places=report.engine?.places,out=new Map<number,PrintedStop>();
 if(!places)return [];
 for(const item of items)for(let n=item.measure??Infinity;n<=(item.endMeasure??item.measure??0);n++){
  const measure=places.sung[n-1]??null;if(measure===null)continue;
  const parts=item.lines?.length?item.lines.map(i=>places.lines[i]??null):[null],known=parts.every((p):p is number=>p!==null)?parts:null;
  const stop=out.get(measure);
  if(!stop){out.set(measure,{measure,parts:known&&[...new Set(known)].sort((a,b)=>a-b),items:[item]});continue;}
  stop.parts=stop.parts&&known&&[...new Set([...stop.parts,...known])].sort((a,b)=>a-b);
  if(!stop.items.some(i=>i.code===item.code&&i.message===item.message&&String(i.lines)===String(item.lines)))stop.items.push(item);
 }
 return [...out.values()].sort((a,b)=>a.measure-b.measure);
}
