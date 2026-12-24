import { RENDER_SOURCE_MAX_BYTES, RENDER_MAX_PIXELS } from './protective-limits.mjs';
import { logLimitHit,logChildError } from './logger.server';
import { sandboxReady,sandboxEnv } from './sandbox.server';
import { mkdir,mkdtemp,open,readFile,rm } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import type { ObjectStorage } from './storage.server';
import { ProviderError,type PageRenderer,type PageInput } from './transcription-provider.server';
export class BoundedPageRenderer implements PageRenderer {
 constructor(private store?:Pick<ObjectStorage,'get'>,private edge=3500){}
 async render(input:PageInput,signal:AbortSignal):Promise<PageInput>{
 if(!await sandboxReady())throw new ProviderError('sandbox_unavailable');
 await mkdir('.transcription-tmp',{recursive:true,mode:0o700});const dir=await mkdtemp('.transcription-tmp/render-');
 try{
 if(signal.aborted)throw new ProviderError('provider_timeout',true);
 const stream=await (this.store??(await import('./storage.server')).storage()).get(input.objectKey);const abort=()=>stream.destroy(new Error('aborted'));signal.addEventListener('abort',abort,{once:true});if(signal.aborted)abort();
 const file=await open(dir+'/source','wx',0o600);let bytes=0;
 const timer=setTimeout(abort,15000);
 try{for await(const chunk of stream){bytes+=chunk.length;if(bytes>RENDER_SOURCE_MAX_BYTES){logLimitHit('render.source_bytes','server',RENDER_SOURCE_MAX_BYTES);throw new ProviderError('invalid_output');}await file.writeFile(chunk);}}finally{clearTimeout(timer);signal.removeEventListener('abort',abort);stream.destroy();await file.close();}
 await new Promise<void>((resolve,reject)=>{
 const child=spawn('python3',[fileURLToPath(new URL('./inspection-sandbox.py',import.meta.url)),process.execPath,'--jitless','--max-old-space-size=192',fileURLToPath(new URL('./page-render.mjs',import.meta.url)),JSON.stringify({path:dir+'/source',dir,contentType:input.contentType,sourcePage:input.sourcePage,edge:this.edge})],{detached:true,stdio:['ignore','ignore','pipe'],env:sandboxEnv()});
 let stderr='';child.stderr.on('data',chunk=>{stderr=(stderr+chunk).slice(-4096);});
 const kill=()=>{if(child.pid){try{process.kill(-child.pid,'SIGKILL');}catch(error){if((error as NodeJS.ErrnoException).code!=='ESRCH')reject(error);}}};const timer=setTimeout(kill,15000);signal.addEventListener('abort',kill,{once:true});if(signal.aborted)kill();
 child.once('error',error=>{clearTimeout(timer);signal.removeEventListener('abort',kill);reject(error);});child.once('close',(code)=>{clearTimeout(timer);signal.removeEventListener('abort',kill);if(code===66)logLimitHit('render.pixels','server',RENDER_MAX_PIXELS);if(code!==0)logChildError('transcription.render',stderr,code);code===0?resolve():reject(new ProviderError(signal.aborted?'provider_timeout':(code===65||code===66)?'render_failed':'infrastructure_error',code!==65&&code!==66));});
 });
 return {...input,raster:await readFile(dir+'/raster.png')};
 }finally{await rm(dir,{recursive:true,force:true});}
 }
}
