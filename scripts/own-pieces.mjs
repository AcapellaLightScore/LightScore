/** A check that brings its own pieces: the app, which starts in the repertoire (D74), fetches none over them. */
const START='async function runBootstrap() {';
export function ownPieces(code) {
 if(!code.includes(START))throw new Error('main.ts: '+START+' is gone, adapt scripts/own-pieces.mjs');
 return code.replace(START,START+' return;');
}
