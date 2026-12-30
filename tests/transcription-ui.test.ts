// @vitest-environment jsdom
import { test,expect,vi } from 'vitest';
import { growthOf,jobPresentation,printedStops,reorderPhotos,reviewItems,type TranscriptionJob } from '../src/transcription-model';
import { tr } from '../src/i18n';
import { inkOf } from '../src/scan-ink';
import { inside,shapesOf } from '../src/scanOriginal';
import { alongside } from '../src/scanScore';
import { bandsOf,gapsOf,placeOfBeat,straighten,type ScanSystem } from '../src/scanStrip';
import { engrave,SPACE } from '../src/scanNotes';
import { bowBelow } from '../src/scanBand';
const job=(patch:Partial<TranscriptionJob>={}):TranscriptionJob=>({id:'job',state:'queued',stage:'queued',pages:[{page_number:0,source_page:1,object_id:'source',content_type:'image/png',state:'queued'}],...patch});
for(const language of ['de','en'] as const){
 for(const [state,key] of [['queued','queued'],['completed','ready'],['failed','failed'],['cancelled','cancelled']] as const)test(`${language} ${state}`,()=>expect(jobPresentation(job({state,stage:state,failure_reason:'cancelled'}),language).text).toBe(tr(key,{reason:tr('cancelled',{},language)},language)));
 for(const reason of ['provider_refusal','provider_timeout','rate_limited','invalid_output','truncated','cancelled','permission_revoked','emergency_stop','processing_paused','model_unavailable','provider_account_error','render_failed','assembly_failed','infrastructure_error','abandoned','sandbox_unavailable'])test(`${language} terminal ${reason}`,()=>{const p=jobPresentation(job({state:'failed',failure_reason:reason}),language);expect(p.text).toContain(tr(reason,{},language));expect(p.text).not.toContain(reason);});
 for(const stage of ['uploading','assembling','validating','processing_paused'])test(`${language} stage ${stage}`,()=>expect(jobPresentation(job({stage}),language).text).toBe(tr(stage==='processing_paused'?'paused':stage,{},language)));
}
test('a scan grows only over pages that are really read',()=>{
 const grown=(state:string,pages:string[],stage='reading')=>growthOf(job({state,stage,pages:pages.map((s,i)=>({page_number:i,source_page:i+1,state:s,object_id:'o',content_type:'image/png'}))}));
 expect(grown('queued',['queued','queued'])).toMatchObject({found:0,mood:'waiting'});
 expect(grown('running',['completed','running','queued','queued'])).toMatchObject({found:.25,mood:'reading'});
 expect(grown('running',['running','running'])).toMatchObject({found:0,mood:'reading'});
 expect(grown('running',['completed','skipped'],'assembling')).toMatchObject({found:1,mood:'checking'});
 expect(grown('failed',['completed','failed'])).toMatchObject({found:.5,mood:'stopped'});
 expect(grown('completed',['completed','completed'])).toMatchObject({found:1,mood:'ready'});
});
test('an engine that reads all pages at once grows by the share it has read',()=>{
 const grown=(read:number|null|undefined,state='running',page='running')=>growthOf(job({state,read,pages:[0,1].map(i=>({page_number:i,source_page:i+1,state:page,object_id:'o',content_type:'image/png'}))}));
 expect(grown(null)).toMatchObject({found:0,mood:'reading'});
 expect(grown(.4)).toMatchObject({found:.4,mood:'reading'});
 expect(grown(1)).toMatchObject({found:1,mood:'checking'}); // found, not firm
 expect(grown(.4,'failed','failed')).toMatchObject({found:.4,mood:'stopped'});
 expect(grown(.4,'running','queued')).toMatchObject({found:0,mood:'waiting'}); // before another try
 expect(growthOf(job({state:'completed',imported_piece_id:'piece'}))).toMatchObject({found:1,mood:'kept'});
 const both=job({state:'running',pages:[0,1].map(i=>({page_number:i,source_page:i+1,state:'running',object_id:'o',content_type:'image/png'}))});
 expect(jobPresentation(both,'de').text).toBe('Alle 2 Seiten werden gelesen');expect(jobPresentation({...both,read:1},'de').text).toBe('Wird geprüft');expect(jobPresentation({...both,pages:both.pages.slice(0,1)},'de').text).toBe('Seite 1 von 1 wird gelesen');
});
test('page segments preserve source order and reading number',()=>{const j=job({state:'running',pages:['completed','skipped','running','failed','cancelled','queued'].map((state,i)=>({page_number:i,source_page:i+1,object_id:'source',content_type:'image/png',state}))});expect(jobPresentation(j,'en')).toEqual({text:'Reading page 3 of 6',segments:['completed','skipped','running','failed','failed','queued']});expect(jobPresentation({...j,imported_piece_id:'piece'},'en').text).toBe('Added to repertoire');});
test('reordering is immutable, supports both directions and bounds',()=>{const list=['a','b','c'];expect(reorderPhotos(list,0,2)).toEqual(['b','c','a']);expect(reorderPhotos(list,2,0)).toEqual(['c','a','b']);expect(reorderPhotos(list,-1,0)).toEqual(list);expect(reorderPhotos(list,0,3)).toEqual(list);expect(list).toEqual(['a','b','c']);});
test('repeated printed measures map by source page and part',()=>{const measures=[{measure:1,part:'S',page:1,localMeasure:'1',model:'fake',promptVersion:'fake'},{measure:5,part:'A',page:2,localMeasure:'1',model:'fake',promptVersion:'fake'}];const items=reviewItems({measures,validation:{structurallyValid:true,accuracy:'unknown',reviewRequired:true,errors:[],warnings:[{code:'measure_duration',measure:5,part:'A'}],uncertainties:[{page:2,part:'A',measure:'1',message:'check'}]}});expect(items.map(i=>[i.kind,i.measure,i.part,i.page])).toEqual([['warning',5,'A',2],['uncertainty',5,'A',2]]);});
test('inclusive synthetic-rest provenance ranges map warnings and local measures without expansion',()=>{const measures=[{measure:10,endMeasure:19,part:'S',page:3,localMeasure:'1',localMeasureEnd:'10',model:'fake',promptVersion:'fake',synthetic:true}];const items=reviewItems({measures,validation:{structurallyValid:true,accuracy:'unknown',reviewRequired:true,errors:[],warnings:[{code:'inferred_tacet_rest',measure:16,part:'S'}],uncertainties:[{page:3,part:'S',measure:'7',reason:'Check rests'}]}});expect(items.map(i=>[i.measure,i.page])).toEqual([[16,3],[16,3]]);expect(items[1].message).toBe('Check rests');});
test('Verovio preserves MusicXML measure ids for review links across systems',async()=>{const [{default:create},{VerovioToolkit}]=await Promise.all([import('verovio/wasm'),import('verovio/esm')]);const toolkit=new VerovioToolkit(await create());toolkit.setOptions({pageWidth:900,pageHeight:1200});const measures=[1,2,3].map(n=>`<measure id="review-measure-${n}" number="${n}">${n===1?'<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>':''}<note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><type>whole</type></note></measure>`).join('');expect(toolkit.loadData(`<score-partwise><part-list><score-part id="S"><part-name>Soprano</part-name></score-part></part-list><part id="S">${measures}</part></score-partwise>`)).toBeTruthy();const svg=Array.from({length:toolkit.getPageCount()},(_,i)=>toolkit.renderToSVG(i+1)).join('');for(const n of [1,2,3])expect(svg).toContain(`id="review-measure-${n}" class="measure"`);});

for(const language of ['de','en'] as const)for(const n of [0,1,2])test(`${language} counts in words ${n}`,()=>{
 expect(tr('doubt',{n},language)).toMatch(language==='de'?(n===1?/^1 Stelle ist /:/^\d Stellen sind /):(n===1?/^1 place is /:/^\d places are /));
 expect(tr('pages',{n,size:'1.4'},language)).toContain(language==='de'?(n===1?'Seite ·':'Seiten ·'):(n===1?'page ·':'pages ·'));
});

test('photo thumbnails decode at 200px and close the bitmap',async()=>{
 const close=vi.fn(),drawImage=vi.fn();vi.stubGlobal('createImageBitmap',vi.fn(async()=>({width:200,height:100,close})));
 vi.stubGlobal('OffscreenCanvas',class {getContext(){return {drawImage};}async convertToBlob(){return new Blob(['small']);}});
 try{const {photoThumbnail}=await import('../src/photo-thumbnail');const file=new File(['photo'],'photo.png');await photoThumbnail(file);expect(createImageBitmap).toHaveBeenCalledWith(file,{resizeWidth:200,resizeQuality:'low'});expect(drawImage).toHaveBeenCalledWith(expect.anything(),0,0,200,100);expect(close).toHaveBeenCalledOnce();}finally{vi.unstubAllGlobals();}
});

const square=(x:number):[number,number][]=>[[x,.1],[x+.1,.1],[x+.2,.1],[x+.2,.3],[x+.1,.3],[x,.3]];
test('what the two readings disagree on becomes places to look at: neighbours together, repeats on the page they are printed on',()=>{
 const uncertain=[{measure:4,parts:[1],code:'rhythm'},{measure:3,parts:[1],code:'rhythm'},{measure:3,parts:[0],code:'rhythm'},{measure:6,parts:[1],code:'rhythm'},{measure:6,parts:[0,1],code:'something_new'}];
 const places={printed:[{page:1,shape:null,staves:[]},{page:2,shape:null,staves:[]}],lines:[0,1],sung:[0,1,0,1,0,null],uncertain};
 const engine={failedSystems:0,syllablesMissing:0,secondReading:'ok',places};
 expect(reviewItems({measures:[],validation:null,engine}).map(i=>[i.measure,i.endMeasure,i.lines,i.page,i.code])).toEqual([[3,4,[1],1,'uncertainRhythm'],[3,3,[0],1,'uncertainRhythm'],[6,6,[1],undefined,'uncertainRhythm'],[6,6,[0,1],undefined,'uncertainNotes']]);
 expect(reviewItems({measures:[],validation:null,engine:{...engine,places:null}})).toEqual([]);expect(reviewItems({measures:[],validation:null,engine:null})).toEqual([]);
});
test('a place on the original is one staff where known, else the whole measure',()=>{
 const a=square(0),b=square(.5),whole=square(.2),place={page:1,shape:whole,staves:[a,null,b]};
 expect(shapesOf(place,null)).toEqual([whole]);expect(shapesOf(place,[0,2])).toEqual([a,b]);expect(shapesOf(place,[0,1])).toEqual([whole]);expect(shapesOf({...place,shape:null},[0])).toEqual([]);
 const leaning:[number,number][]=[[.2,.1],[.3,.1],[.4,.1],[.3,.3],[.2,.3],[.1,.3]];
 expect(inside(leaning,.22,.12)).toBe(true);expect(inside(leaning,.12,.12)).toBe(false);expect(inside(leaning,.12,.29)).toBe(true);
});
test('both columns move together line by line',()=>{
 const anchors=[{from:100,to:50},{from:300,to:250},{from:500,to:300}];
 expect([0,100,200,400,900].map(y=>alongside(y,anchors))).toEqual([50,50,150,275,300]);expect(alongside(5,[])).toBeNull();
});
test('only what is printed is lifted off a page: shadows stay out, the table beside it stays dark',()=>{
 const w=440,h=440,rgba=new Uint8ClampedArray(w*h*4);
 for(let y=0;y<h;y++)for(let x=0;x<w;x++){
  let g=x<40?20:240-120*(y/h); // a dark table on the left, a shadow growing downwards on the sheet
  if(x>=100&&x<400&&[100,340].includes(y))g*=.25; // two staff lines, the second deep in the shadow
  rgba.set([g,g,g,255],(y*w+x)*4);
 }
 const ink=inkOf(rgba,w,h),at=(x:number,y:number)=>ink[y*w+x];
 expect(at(250,100)).toBeGreaterThan(200);expect(at(250,340)).toBeGreaterThan(200);
 for(const [x,y] of [[250,200],[250,420],[250,96],[10,200],[30,400]])expect(at(x,y),`${x},${y}`).toBeLessThan(20);
});
test('one finding in several voices is one place, named by voice; a normal pickup is no finding for an engine that reads twice',()=>{
 const w=(code:string,measure:number,part:string)=>({code,measure,part}),validation={structurallyValid:true,accuracy:'unknown' as const,reviewRequired:true as const,errors:[],uncertainties:[],warnings:[w('pickup_or_final_measure',1,'P1'),w('measure_duration',5,'P1'),w('measure_duration',5,'P2'),w('measure_duration',6,'P2'),w('empty_measure',5,'P2'),w('measure_duration',5,'X')]};
 const engine={failedSystems:0,syllablesMissing:0,secondReading:'ok',places:null};
 expect(reviewItems({measures:[],validation,engine},['P1','P2']).map(i=>[i.code,i.measure,i.lines])).toEqual([['measure_duration',5,[0,1]],['measure_duration',6,[1]],['empty_measure',5,[1]],['measure_duration',5,undefined]]);
 expect(reviewItems({measures:[],validation},['P1','P2'])[0].code).toBe('pickup_or_final_measure');
});
test('one stop per printed measure: repeats are printed once, all voices of a measure are looked at together',()=>{
 const uncertain=[{measure:1,parts:[1],code:'rhythm'},{measure:3,parts:[1],code:'rhythm'},{measure:3,parts:[3],code:'something_new'},{measure:4,parts:[0],code:'rhythm'},{measure:5,parts:[0],code:'rhythm'}];
 const report={measures:[],validation:null,engine:{failedSystems:0,syllablesMissing:0,secondReading:'ok',places:{printed:[{page:1,shape:null,staves:[]},{page:1,shape:null,staves:[]}],lines:[0,0,1,2],sung:[0,1,0,1,null],uncertain}}};
 const stops=printedStops(report,reviewItems(report));
 expect(stops.map(s=>[s.measure,s.parts,s.items.map(i=>i.code)])).toEqual([[0,[0,2],['uncertainRhythm','uncertainNotes']],[1,[0],['uncertainRhythm']]]);
 expect(printedStops({...report,engine:{...report.engine,places:null}},[])).toEqual([]);
});
/** A page of 400 x 300, two staves of two measures, 5 px to a staff space, falling to the right by 40 px. */
const fallen=(x:number)=>(x-50)/300*40;
const slanted:ScanSystem={page:1,numbers:['1','2'],widths:[30,30],of:[0,1],notes:[[[[0,.2],[2,.6]],[]],[[[0,.3]],[]]],
 staves:[100,180].map(y=>Array.from({length:9},(_,i):[number,number,number,number]=>{const x=50+i*37.5;return [x/400,(y+fallen(x))/300,0,20/300];}))};
test('a strip of the photo is laid straight, and the strips of all voices meet without a gap',()=>{
 const data=new Uint8ClampedArray(400*300*4).fill(255);
 for(let x=0;x<400;x++)for(const y of [100,180])for(const d of [0,1])data[(Math.round(y+fallen(x))+d)*1600+x*4]=0; // red is missing on the middle lines
 const gaps=gapsOf(slanted,400/300),bands=bandsOf(slanted,gaps);expect(gaps[0]).toBeCloseTo(16,0);expect(bands[0].down+bands[1].up).toBeCloseTo(gaps[0],5);
 for(const k of [0,1]){
  const strip=straighten({data,width:400,height:300},slanted,k,bands[k],0,60,5),row=(x:number)=>{let best=0;for(let y=0;y<strip.height;y++)if(strip.data[(y*strip.width+x)*4]<strip.data[(best*strip.width+x)*4])best=y;return best;};
  expect(strip.width).toBe(300);for(const x of [5,150,290])expect(Math.abs(row(x)-bands[k].up*5)).toBeLessThan(3);
 }
});
test('the sounding beat stands between the notes of all voices',()=>{
 expect(placeOfBeat(slanted,0,0,4)).toBeCloseTo(.3);expect(placeOfBeat(slanted,0,2,4)).toBeCloseTo(.6);expect(placeOfBeat(slanted,0,3,4)).toBeCloseTo(.8);expect(placeOfBeat(slanted,0,4,4)).toBe(1);
 expect(placeOfBeat(slanted,1,0,4)).toBeLessThan(.1);
});
test('notes the photo puts too close together, or in the wrong order, still keep a distance',async()=>{
 const note=(step:string)=>`<note><pitch><step>${step}</step><octave>4</octave></pitch><duration>1</duration><voice>1</voice><type>quarter</type></note>`;
 const xml=`<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Alt</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>${note('G')+note('A')+note('G')+note('A')}</measure></part></score-partwise>`;
 const at=async(places:[number,number][])=>[...(await engrave(xml,[{...slanted,numbers:['1'],widths:[30],staves:[slanted.staves[0]],of:[0],notes:[[places]]}],i=>i)).heads[0].values()].map(h=>h[0]);
 const good=await at([[0,.2],[1,.4],[2,.6],[3,.8]]);expect(good[1]-good[0]).toBeCloseTo(.2*30*SPACE,-1); // as printed
 for(const bad of [[[0,.2],[1,.21],[2,.22],[3,.8]],[[0,.2],[1,.5],[2,.45],[3,.8]]] as [number,number][][]){const x=await at(bad);for(let i=1;i<4;i++)expect(x[i]-x[i-1]).toBeGreaterThan(1.5*SPACE);}
});
test('a bow stands away from the stems; two voices on a staff have theirs outside',()=>{
 const up={ys:[0],stem:-40},down={ys:[0],stem:40};
 expect([bowBelow(null,true,[up,up]),bowBelow(null,true,[down,down]),bowBelow(null,false,[up,up]),bowBelow(null,false,[up,down])]).toEqual([true,false,true,false]);
 expect([bowBelow('above',true,[up,up]),bowBelow('below',true,[down,down])]).toEqual([false,true]);
});
test('our notes take the places of the printed ones; whole rests and a change of clef are never lost',async()=>{
 const attributes='<attributes><divisions>1</divisions><key><fifths>-1</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>';
 const note=(step:string,long:number,type:string,more='')=>`<note><pitch><step>${step}</step><octave>4</octave></pitch><duration>${long}</duration><voice>1</voice><type>${type}</type>${more}</note>`,rest='<note><rest measure="yes"/><duration>4</duration><voice>1</voice></note>';
 const lyric='<lyric><syllabic>begin</syllabic><text>A&lt;b</text></lyric>';
 const xml=`<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Alt</part-name></score-part><score-part id="P2"><part-name>Bass</part-name></score-part></part-list>
 <part id="P1"><measure number="1">${attributes}${note('G',4,'whole',lyric)}</measure><measure number="2"><attributes><clef><sign>F</sign><line>4</line></clef></attributes>${note('C',2,'half')}${note('D',2,'half')}</measure></part>
 <part id="P2"><measure number="1">${attributes}${rest}</measure><measure number="2">${rest}</measure></part></score-partwise>`;
 const system:ScanSystem={...slanted,notes:[[[[0,.5]],[[0,.25],[2,.75]]],[[],[]]]},ours=await engrave(xml,[system],i=>i);
 const [alt,bass]=ours.systems[0],signs=(s:string)=>(s.match(/<use/g)??[]).length;
 expect(ours.lines.map(l=>[l.name,l.part,l.ruled])).toEqual([['Alt',0,5],['Bass',1,5]]);
 expect(alt[0]).toContain('>A&lt;b-</text>');expect(alt[0]).toContain(`x="${(15*SPACE).toFixed(1)}"`);
 expect(alt[0].match(/class="clef"/g)).toHaveLength(2);expect(alt[1].match(/class="note tx-n\d+x\d+x\d+"/g)).toHaveLength(2);
 for(const measure of bass)expect(measure).toContain('mRest');expect(signs(ours.glyphs)).toBe(0);expect(ours.glyphs).toMatch(/id="tx-g/);
 await expect(engrave(xml,[{...system,numbers:['1']}],i=>i)).rejects.toThrow();
 // One line set anew is drawn as the whole piece would have it, with the clef, key and time that hold there.
 const [one,two]=[0,1].map(m=>({...system,numbers:[system.numbers[m]],widths:[30],notes:system.notes.map(l=>[l[m]])})),whole=await engrave(xml,[one,two],i=>i),fresh=(await engrave(xml.replaceAll('<step>D<','<step>E<'),[one,two],i=>i,{before:whole,systems:[1]}));
 expect(fresh.systems[0]).toBe(whole.systems[0]);expect(fresh.systems[1]).not.toEqual(whole.systems[1]);
 const shape=(s:string)=>[...s.matchAll(/class="(\w+)|href="(#[^"]+)/g)].map(m=>m[1]??m[2]);expect(shape((await engrave(xml,[one,two],i=>i,{before:whole,systems:[1]})).systems[1].flat().join(''))).toEqual(shape(whole.systems[1].flat().join('')));
});
