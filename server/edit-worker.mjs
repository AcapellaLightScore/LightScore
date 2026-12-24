import { parentPort,workerData } from 'node:worker_threads';
import { tsImport } from 'tsx/esm/api';
try{const {editedSong}=await tsImport('./transcription-edits.server.ts',import.meta.url);parentPort.postMessage({result:editedSong(workerData)});}catch(error){parentPort.postMessage({error:error.reason??'infrastructure_error'});}
