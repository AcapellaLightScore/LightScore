// The app's symbol, made of its mark (src/mark.ts) and the theme's colours: favicon.svg and the icons a phone
// puts on its home screen. Run it again after a change of either: node scripts/app-icons.mjs
import fs from 'node:fs/promises';
import {chromium} from 'playwright';
import {MARK_LIGHT,MARK_VOICES,markPaths} from '../src/mark.ts';
import {withRoles} from './design-assets.mjs';
/** corner: 0 where the phone cuts the shape itself. glow: the light the voices throw on the paper. */
function symbol({size,margin,corner=0,glow=0}) {
 const paths=markPaths({size,margin}),tile=fill=>`<rect width="${size}" height="${size}" rx="${corner*size}" fill="${fill}"/>`;
 const voices=paths.map((d,i)=>`<path d="${d}" fill="var(--ds-icon-voice-${MARK_VOICES[i]})"/>`).join('');
 const stop=(at,light)=>`<stop offset="${at}" stop-color="var(--ds-icon-light)" stop-opacity="${light}"/>`;
 return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${size} ${size}" width="${size}" height="${size}"><defs>`
  +`<linearGradient id="light" gradientUnits="userSpaceOnUse" x1="${margin*size}" x2="${(1-margin)*size}">${MARK_LIGHT.map(([at,light])=>stop(at.toFixed(2),light)).join('')}</linearGradient>`
  +`<radialGradient id="lamp" cx=".12" cy="-.1" r="1.1"><stop stop-color="var(--ds-icon-lamp)"/><stop offset="1" stop-color="var(--ds-icon-lamp)" stop-opacity="0"/></radialGradient>`
  +(glow?`<filter id="glow" x="-20%" y="-60%" width="140%" height="220%"><feGaussianBlur stdDeviation="${size*.028}"/></filter>`:'')
  +`</defs>${tile('var(--ds-icon-ground)')}${tile('url(#lamp)')}${glow?`<g filter="url(#glow)" opacity="${glow}">${voices}</g>`:''}${voices}<g fill="url(#light)">${paths.map(d=>`<path d="${d}"/>`).join('')}</g></svg>`;
}
await fs.writeFile(new URL('../src/design-system/assets/favicon.svg',import.meta.url),symbol({size:64,margin:.09,corner:.23})+'\n');
const browser=await chromium.launch({args:['--no-sandbox']});
try {
 // A maskable icon keeps to the middle four fifths; iOS and Android round the corners themselves.
 for(const [name,size,margin] of [['icon-192',192,.13],['icon-512',512,.13],['icon-maskable-512',512,.19],['apple-touch-icon',180,.13]]) {
  const page=await browser.newPage({viewport:{width:size,height:size}});
  await page.setContent(`<body style="margin:0">${withRoles(symbol({size:512,margin,glow:.5})).replace('width="512" height="512">',`width="${size}" height="${size}">`)}`);
  await page.screenshot({path:new URL(`../public/${name}.png`,import.meta.url).pathname});
  await page.close();
 }
} finally { await browser.close(); }
