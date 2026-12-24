// @vitest-environment jsdom
import { test,expect,vi } from 'vitest';
import { growthOf,jobPresentation,reorderPhotos,reviewItems,type TranscriptionJob } from '../src/transcription-model';
import { tr } from '../src/i18n';
const job=(patch:Partial<TranscriptionJob>={}):TranscriptionJob=>({id:'job',state:'queued',stage:'queued',pages:[{page_number:0,source_page:1,object_id:'source',content_type:'image/png',state:'queued'}],...patch});
for(const language of ['de','en'] as const){
 for(const [state,key] of [['queued','queued'],['completed','ready'],['failed','failed'],['cancelled','cancelled']] as const)test(`${language} ${state}`,()=>expect(jobPresentation(job({state,stage:state,failure_reason:'cancelled'}),language).text).toBe(tr(key,{reason:tr('cancelled',{},language)},language)));
 for(const reason of ['provider_refusal','provider_timeout','rate_limited','invalid_output','truncated','cancelled','permission_revoked','emergency_stop','processing_paused','model_unavailable','provider_account_error','render_failed','assembly_failed','infrastructure_error','abandoned','sandbox_unavailable'])test(`${language} terminal ${reason}`,()=>{const p=jobPresentation(job({state:'failed',failure_reason:reason}),language);expect(p.text).toContain(tr(reason,{},language));expect(p.text).not.toContain(reason);});
 for(const stage of ['uploading','assembling','validating','processing_paused'])test(`${language} stage ${stage}`,()=>expect(jobPresentation(job({stage}),language).text).toBe(tr(stage==='processing_paused'?'paused':stage,{},language)));
}
test('a scan grows only over pages that are really read',()=>{
 const grown=(state:string,pages:string[],stage='reading')=>growthOf(job({state,stage,pages:pages.map((s,i)=>({page_number:i,source_page:i+1,state:s,object_id:'o',content_type:'image/png'}))}));
 expect(grown('queued',['queued','queued'])).toMatchObject({solid:0,front:0,mood:'waiting'});
 expect(grown('running',['completed','running','queued','queued'])).toMatchObject({solid:.25,front:.5,mood:'growing'});
 expect(grown('running',['running','running'])).toMatchObject({solid:0,front:1,mood:'growing'});
 expect(grown('running',['completed','skipped'],'assembling')).toMatchObject({solid:.94,front:1,mood:'growing'});
 expect(grown('failed',['completed','failed'])).toMatchObject({solid:.5,front:.5,mood:'stopped'});
 expect(grown('completed',['completed','completed'])).toMatchObject({solid:1,front:1,mood:'done'});
});
test('an engine that reads all pages at once grows by the share it has read',()=>{
 const grown=(read:number|null|undefined,state='running',page='running')=>growthOf(job({state,read,pages:[0,1].map(i=>({page_number:i,source_page:i+1,state:page,object_id:'o',content_type:'image/png'}))}));
 expect(grown(null)).toMatchObject({solid:0,front:1,mood:'growing'});
 expect(grown(.4)).toMatchObject({solid:.4,front:1,mood:'growing'});
 expect(grown(1)).toMatchObject({solid:.94,front:1,mood:'growing'}); // checking is still to come
 expect(grown(.4,'failed','failed')).toMatchObject({solid:.4,front:.4,mood:'stopped'});
 expect(grown(.4,'running','queued')).toMatchObject({solid:0,front:0,mood:'waiting'}); // before another try
 const both=job({state:'running',pages:[0,1].map(i=>({page_number:i,source_page:i+1,state:'running',object_id:'o',content_type:'image/png'}))});
 expect(jobPresentation(both,'de').text).toBe('Alle 2 Seiten werden gelesen');expect(jobPresentation({...both,pages:both.pages.slice(0,1)},'de').text).toBe('Seite 1 von 1 wird gelesen');
});
test('page segments preserve source order and reading number',()=>{const j=job({state:'running',pages:['completed','skipped','running','failed','cancelled','queued'].map((state,i)=>({page_number:i,source_page:i+1,object_id:'source',content_type:'image/png',state}))});expect(jobPresentation(j,'en')).toEqual({text:'Reading page 3 of 6',segments:['completed','skipped','running','failed','failed','queued']});expect(jobPresentation({...j,imported_piece_id:'piece'},'en').text).toBe('Added to repertoire');});
test('reordering is immutable, supports both directions and bounds',()=>{const list=['a','b','c'];expect(reorderPhotos(list,0,2)).toEqual(['b','c','a']);expect(reorderPhotos(list,2,0)).toEqual(['c','a','b']);expect(reorderPhotos(list,-1,0)).toEqual(list);expect(reorderPhotos(list,0,3)).toEqual(list);expect(list).toEqual(['a','b','c']);});
test('repeated printed measures map by source page and part',()=>{const measures=[{measure:1,part:'S',page:1,localMeasure:'1',model:'fake',promptVersion:'fake'},{measure:5,part:'A',page:2,localMeasure:'1',model:'fake',promptVersion:'fake'}];const items=reviewItems({measures,validation:{structurallyValid:true,accuracy:'unknown',reviewRequired:true,errors:[],warnings:[{code:'measure_duration',measure:5,part:'A'}],uncertainties:[{page:2,part:'A',measure:'1',message:'check'}]}});expect(items.map(i=>[i.kind,i.measure,i.part,i.page])).toEqual([['warning',5,'A',2],['uncertainty',5,'A',2]]);});
test('inclusive synthetic-rest provenance ranges map warnings and local measures without expansion',()=>{const measures=[{measure:10,endMeasure:19,part:'S',page:3,localMeasure:'1',localMeasureEnd:'10',model:'fake',promptVersion:'fake',synthetic:true}];const items=reviewItems({measures,validation:{structurallyValid:true,accuracy:'unknown',reviewRequired:true,errors:[],warnings:[{code:'inferred_tacet_rest',measure:16,part:'S'}],uncertainties:[{page:3,part:'S',measure:'7',reason:'Check rests'}]}});expect(items.map(i=>[i.measure,i.page])).toEqual([[16,3],[16,3]]);expect(items[1].message).toBe('Check rests');});
test('Verovio preserves MusicXML measure ids for review links across systems',async()=>{const [{default:create},{VerovioToolkit}]=await Promise.all([import('verovio/wasm'),import('verovio/esm')]);const toolkit=new VerovioToolkit(await create());toolkit.setOptions({pageWidth:900,pageHeight:1200});const measures=[1,2,3].map(n=>`<measure id="review-measure-${n}" number="${n}">${n===1?'<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>':''}<note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><type>whole</type></note></measure>`).join('');expect(toolkit.loadData(`<score-partwise><part-list><score-part id="S"><part-name>Soprano</part-name></score-part></part-list><part id="S">${measures}</part></score-partwise>`)).toBeTruthy();const svg=Array.from({length:toolkit.getPageCount()},(_,i)=>toolkit.renderToSVG(i+1)).join('');for(const n of [1,2,3])expect(svg).toContain(`id="review-measure-${n}" class="measure"`);});

for(const language of ['de','en'] as const)for(const n of [0,1,2])test(`${language} review counts ${n}`,()=>{
 const text=tr('counts',{warnings:n,uncertainties:n},language);
 expect(text).toBe(language==='de'?`${n} ${n===1?'Warnung':'Warnungen'} · ${n} ${n===1?'Unsicherheit':'Unsicherheiten'}`:`${n} ${n===1?'warning':'warnings'} · ${n} ${n===1?'uncertainty':'uncertainties'}`);
 expect(tr('pages',{n,size:'1.4'},language)).toContain(language==='de'?(n===1?'Seite ·':'Seiten ·'):(n===1?'page ·':'pages ·'));
});

test('photo thumbnails decode at 200px and close the bitmap',async()=>{
 const close=vi.fn(),drawImage=vi.fn();vi.stubGlobal('createImageBitmap',vi.fn(async()=>({width:200,height:100,close})));
 vi.stubGlobal('OffscreenCanvas',class {getContext(){return {drawImage};}async convertToBlob(){return new Blob(['small']);}});
 try{const {photoThumbnail}=await import('../src/photo-thumbnail');const file=new File(['photo'],'photo.png');await photoThumbnail(file);expect(createImageBitmap).toHaveBeenCalledWith(file,{resizeWidth:200,resizeQuality:'low'});expect(drawImage).toHaveBeenCalledWith(expect.anything(),0,0,200,100);expect(close).toHaveBeenCalledOnce();}finally{vi.unstubAllGlobals();}
});
