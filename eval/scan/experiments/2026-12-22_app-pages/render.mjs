// The pages of compare.py's pieces as the app's bounded renderer makes them (4400 px, EngineWorker's size).
// The renderer's sandbox needs Linux: run it in an image with the app, python3, libseccomp2 and poppler-utils,
//   docker run --rm -v $PWD/render.mjs:/app/render.mjs:ro -v "$SCANEVAL_DATA":/in:ro \
//     -v "$SCANEVAL_DATA/runs/2026-12-22_app-pages/pages":/out <env as in tests/transcription-engine.test.ts> <image> node --import tsx render.mjs
import {writeFileSync,createReadStream,mkdirSync} from 'node:fs';
const {BoundedPageRenderer}=await import('/app/server/page-renderer.server.ts');
const jobs={'nachtigall__photo':['leicht/Nachtigall/Fotos/IMG_5929.JPG','leicht/Nachtigall/Fotos/IMG_5930.JPG','leicht/Nachtigall/Fotos/IMG_5931.JPG'],
'crucifixus__photo':[0,1,2,3].map(i=>`schwer/Crucifixus/Fotos/IMG_602${i}.JPG`),'we-will-rock-you__photo':["leicht/We will rock you/Fotos/IMG_6030.JPG", "leicht/We will rock you/Fotos/IMG_6031.JPG"],
'nachtigall__pdf':[1,2,3].map(n=>['leicht/Nachtigall/Nachtigall.pdf',n])};
for(const [name,files] of Object.entries(jobs)){mkdirSync('/out/'+name,{recursive:true});let i=0;for(const f of files){const [file,page]=Array.isArray(f)?f:[f,1];i++;
const r=await new BoundedPageRenderer({get:async()=>createReadStream('/in/'+file)},4400).render({objectKey:'x',contentType:file.endsWith('.pdf')?'application/pdf':'image/jpeg',sourcePage:page,pageIndex:i-1},new AbortController().signal);
writeFileSync(`/out/${name}/page-${String(i).padStart(3,'0')}.png`,r.raster);console.log(name,i,r.raster.length);}}
process.exit(0);
