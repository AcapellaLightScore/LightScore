// The app with the scan engine switched on, in Linux containers on this computer (docs/DEVELOPMENT.md).
// npm run scan:local            build, start, open the browser
// npm run scan:local -- stop    stop and remove the containers (scores and accounts stay)
// npm run scan:local -- logs    follow the log
// Starting costs nothing. Every piece read in it is a paid OpenAI call.
import { spawnSync } from 'node:child_process';
import { existsSync,readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { parseEnv } from 'node:util';

const root=fileURLToPath(new URL('..',import.meta.url)),port=process.env.SCAN_LOCAL_PORT??'3100';
const fail=text=>{console.error(text);process.exit(1);};
const run=(args,env={},quiet=false)=>spawnSync('docker',args,{cwd:root,env:{...process.env,...env},encoding:'utf8',stdio:quiet?'pipe':'inherit'});
const compose=['compose','-f','compose.scan.yaml'];
// Compose wants every variable even to stop; the real values are only needed to start.
const placeholders={BETTER_AUTH_SECRET:'unused',OPENAI_API_KEY:'unused'};

const command=process.argv[2]??'start';
if(!['start','stop','logs'].includes(command))fail('Usage: npm run scan:local [-- stop | logs]');
if(run(['info','--format','{{.ServerVersion}}'],{},true).status!==0)fail('Docker is not running. Start Docker Desktop and try again.');
if(command==='stop')process.exit(run([...compose,'down'],placeholders).status??1);
if(command==='logs')process.exit(run([...compose,'logs','--follow','--tail','100'],placeholders).status??1);

const file=root+'.env',local=existsSync(file)?parseEnv(readFileSync(file,'utf8')):{};
if(!local.BETTER_AUTH_SECRET)fail('.env with BETTER_AUTH_SECRET is missing (see docs/DEVELOPMENT.md).');
const keychain=()=>process.platform==='darwin'?spawnSync('security',['find-generic-password','-s','OPENAI_API_KEY','-w'],{encoding:'utf8'}).stdout?.trim():'';
const key=process.env.OPENAI_API_KEY||local.OPENAI_API_KEY||keychain();
if(!key)fail('No OPENAI_API_KEY in the environment, in .env or in the macOS keychain.');

// Database, storage and mail are the ones of compose.yaml. Started if stopped, never created or changed here.
if(run(['compose','-p','lightscore-foundation','start'],{},true).status!==0)fail('The local database is missing. Run "docker compose up -d --wait" first (see docs/DEVELOPMENT.md).');

const env={BETTER_AUTH_SECRET:local.BETTER_AUTH_SECRET,OPENAI_API_KEY:key,S3_BUCKET:local.S3_BUCKET??'lightscore',SCAN_LOCAL_PORT:port};
if(run([...compose,'up','--build','--detach','--remove-orphans'],env).status!==0)fail('Starting failed.');
const url=`http://localhost:${port}`;let state='no answer';
for(let i=0;i<60;i++){
 try{const answer=await (await fetch(`${url}/readyz`)).json();state=JSON.stringify(answer);if(answer.status==='ready'&&answer.transcription)break;}catch{/* still starting */}
 if(i===59)fail(`The app did not get ready: ${state}. See: npm run scan:local -- logs`);
 await new Promise(done=>setTimeout(done,1000));
}
if(!run([...compose,'ps','--status','running','--services'],env,true).stdout.split('\n').includes('worker'))fail('The scan worker stopped. See: npm run scan:local -- logs');
console.log(`\nReady: ${url}\nEvery piece you read there is a paid OpenAI call.\nStop with: npm run scan:local -- stop`);
if(process.platform==='darwin'&&!process.env.SCAN_LOCAL_NO_OPEN)spawnSync('open',[url]);
