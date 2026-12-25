import { readTheme } from './design-system/theme';

/** Longer than this nothing waits for a face: a stand-in is better than nothing. */
const PATIENCE_MS = 1500;

/** The faces a screen is set in are here (or have kept it waiting long enough), so that it never shows itself in stand-ins first (D74). */
export async function facesReady() {
  const { fonts, roles } = readTheme();
  const faces = new Set([fonts.body, fonts.mono, fonts['song-title'], fonts.mark, fonts.brand, fonts.script, roles['type-library-heading-font-family']]);
  await Promise.race([
    Promise.allSettled([...faces].map((face) => document.fonts.load(`1em ${face}`))),
    new Promise((done) => setTimeout(done, PATIENCE_MS)),
  ]);
}
