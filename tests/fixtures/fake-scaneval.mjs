// Stands in for `scaneval recognize`: same arguments, same files, no Python and no paid call.
// Mode "hang:0.5" notes that half has been read before it waits.
// Usage: node fake-scaneval.mjs <mode> recognize --photos|--pdf-pages <files> --out <folder>
import { copyFileSync,mkdirSync,readFileSync,writeFileSync } from 'node:fs';
import { basename,join } from 'node:path';
const [mode,command,flag,...rest]=process.argv.slice(2);
const at=rest.indexOf('--out'),pages=rest.slice(0,at),out=rest[at+1];
if(command!=='recognize'||!['--photos','--pdf-pages'].includes(flag)||at<1)process.exit(2);
mkdirSync(out,{recursive:true});
if(process.env.TMPDIR)writeFileSync(join(out,'seen.json'),JSON.stringify({flag,pages:pages.map(p=>[basename(p),readFileSync(p).length]),env:Object.keys(process.env).sort()}));
const source=mode.startsWith('file:')?mode.slice(5):undefined;
const xml=name=>`<?xml version="1.0" encoding="utf-8"?>\n<score-partwise version="4.0">\n  <part-list><score-part id="P1"><part-name>${name}</part-name></score-part></part-list>\n  <part id="P1"><measure number="0" implicit="yes"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes><note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice><type>whole</type></note></measure></part>\n</score-partwise>\n`;
const shape=[[.1,.1],[.5,.1],[.9,.1],[.9,.3],[.5,.3],[.1,.3]];
const places={printed:[{number:'0',page:1,shape,staves:[shape]}],lines:[0],sung:[0],uncertain:[{measure:1,parts:[0],code:'rhythm'}]};
const compare=[{page:1,numbers:['0'],widths:[20],staves:[[.1,.3,.5,.7,.9].map(x=>[x,.2,0,.02])],of:[0],notes:[[[[0,.3]]]]}];
const divided=mode==='divided';
const finish=(extra={})=>{
 const files={musicxml:join(out,'prediction.musicxml'),split_musicxml:divided?join(out,'prediction.split.musicxml'):null,sung_musicxml:join(out,'prediction.sung.musicxml')};
 const ok=!extra.error_kind;
 if(ok){writeFileSync(files.musicxml,xml('plain'));if(divided)writeFileSync(files.split_musicxml,xml('split'));source?copyFileSync(source,files.sung_musicxml):writeFileSync(files.sung_musicxml,mode==='bad-music'?'<score-partwise/>':xml('sung'));}
 writeFileSync(join(out,'result.json'),JSON.stringify({ok,workdir:out,...(ok?files:{musicxml:null,split_musicxml:null,sung_musicxml:null}),sung_unresolved:0,parts:['S'],split_parts:divided?[{name:'S 1',part:0,extra:true},{name:'S',part:0,extra:false}]:[],
  uncertain:ok?[{first:0,last:0,part:0,split_parts:[0],code:'disagree',why:'private detail'}]:[],photos:[],rejected:[],second_reading:'ok',second_reading_systems:[1,1],failed_systems:[],complete:ok,
  places:mode==='odd-places'?{printed:'?'}:places,compare:mode==='odd-compare'?[{page:'?'}]:compare,readings:mode==='odd-places'?[{measure:'?'}]:[{measure:0,part:0,notes:[['2','C4'],['2','D4']]}],error_kind:null,error:null,escalation:{},notes:[],cost_usd:0.21,seconds:1.5,version:'harness-v38',...extra}));
 process.exit(ok?0:1);
};
if(mode==='crash')process.exit(3);
else if(mode==='hang'||mode.startsWith('hang:')){if(mode!=='hang')writeFileSync(join(out,'progress.json'),JSON.stringify({stage:'read',read:JSON.parse(mode.slice(5))}));process.on('SIGTERM',()=>finish({error_kind:'cancelled',cost_usd:0.07}));setInterval(()=>{},1000);writeFileSync(join(out,'ready'),'');}
else if(mode==='deaf'){process.on('SIGTERM',()=>{});setInterval(()=>{},1000);writeFileSync(join(out,'ready'),'');}
else if(mode.startsWith('error:'))finish({error_kind:mode.slice(6),error:'private detail',cost_usd:0.03});
else if(mode==='outside')finish({sung_musicxml:process.argv[1]});
else if(mode==='printed-outside')finish({musicxml:process.argv[1]});
else finish();
