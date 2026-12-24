import { z } from 'zod';
import { applyEdits,ticksOf } from '../src/scan-edit';
import { validateMusicDocument } from '../src/score-validation';
import { scoreDocument } from './score-assembly.server';
import { ProviderError } from './transcription-provider.server';

/** Corrections of a scan (src/scan-edit.ts), stored beside the result, which stays as it was read. */
const length=z.string().max(4).refine(l=>{try{return ticksOf(l)>0;}catch{return false;}}),index=z.number().int().nonnegative();
const note=z.object({
 from:index.max(1000).nullable(),length:length.optional(),pitches:z.array(z.string().regex(/^[A-G](##|#|bb|b)?[0-8]$/)).max(16).optional(),
 words:z.array(z.object({verse:z.string().max(20),text:z.string().max(80)}).strict()).max(20).optional(),
 /** Ties per head; the ends of slurs, see EditedNote. */ties:z.array(z.boolean()).max(16).optional(),bows:z.array(z.string().regex(/^[()~][a-z0-9]{1,18}$/)).max(16).optional(),
}).strict();
const cell=z.object({measure:index.max(10000),part:index.max(64),staff:z.string().max(10),voice:z.string().max(10),notes:z.array(note).max(1000)}).strict();
/** What changed since the last time: requests are small, and two people can work on different measures. */
export const editsInput=z.object({/** A cell without notes reads as it was read again. */cells:z.array(cell).max(1000),settled:z.array(index.max(10000)).max(10000),unsettled:z.array(index.max(10000)).max(10000)}).strict();
export type EditsChange=z.infer<typeof editsInput>;
/** revision: grows with every change to the notes, so that a song can tell whether it has them. */
export type StoredEdits={revision:number;cells:EditsChange['cells'];settled:number[]};
const key=(c:EditsChange['cells'][number])=>[c.measure,c.part,c.staff,c.voice].join('|');
export function mergeEdits(stored:StoredEdits|null|undefined,change:EditsChange):StoredEdits{
 const cells=new Map((stored?.cells??[]).map(c=>[key(c),c])),settled=new Set(stored?.settled??[]);
 for(const c of change.cells)if(c.notes.length)cells.set(key(c),c);else cells.delete(key(c));
 for(const m of change.settled)settled.add(m);for(const m of change.unsettled)settled.delete(m);
 return {revision:(stored?.revision??0)+(change.cells.length?1:0),cells:[...cells.values()],settled:[...settled].sort((a,b)=>a-b)};
}

export type SongSource={sung:string;printed:string;cells:StoredEdits['cells'];/** Per part of the song the printed one it comes from. */lines:(number|null)[];/** Per measure of the song the printed one. */measures:(number|null)[]};
/** The song with the corrections in it. Heavy on long scores: runs in a thread of its own (edit-worker.mjs). */
export function editedSong({sung,printed,cells,lines,measures}:SongSource):string{
 const song=scoreDocument(sung),page=scoreDocument(printed);
 try{
  applyEdits(song.window.document,page.window.document,cells,i=>lines[i]??null,i=>measures[i]??null);
  if(!validateMusicDocument(song.window.document).structurallyValid)throw new ProviderError('invalid_output');
  return new song.window.XMLSerializer().serializeToString(song.window.document);
 }finally{song.window.close();page.window.close();}
}
