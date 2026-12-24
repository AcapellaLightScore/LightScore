import { parentPort,workerData } from 'node:worker_threads';
import { tsImport } from 'tsx/esm/api';
try{const {scoreDocument}=await tsImport('./score-assembly.server.ts',import.meta.url);const {validateMusicDocument}=await tsImport('../src/score-validation.ts',import.meta.url);const dom=scoreDocument(workerData);parentPort.postMessage({result:validateMusicDocument(dom.window.document)});}catch(error){parentPort.postMessage({error:error.reason??'infrastructure_error'});}
