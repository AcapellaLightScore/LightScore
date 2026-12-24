import { normalizeColor } from './design-system/theme/color';
import { readTheme, subscribeTheme, type ThemeSnapshot } from './design-system/theme';
// Compatibility bindings for existing consumers. Values are resolved only on the client and
// updated before consumers repaint; new renderer inputs use the immutable snapshot directly.
export let INK0: string, INK1: string, PAPER: string, QUERY: string;
export let MARK_WEIGHT: number, BRAND_WEIGHT: number;
subscribeTheme(theme => {
  INK0 = theme.color('canvas-surface-sunken').css; INK1 = theme.color('canvas-surface').css;
  PAPER = theme.color('score-paper').css;
  QUERY = theme.color('score-query').css;
  MARK_WEIGHT = Number(theme.roles['weight-mark']); BRAND_WEIGHT = Number(theme.roles['weight-brand']);
}, { immediate: true });

/** The print colour at the given opacity -- hairlines, grid, secondary text. */
export function paper(alpha: number, theme = readTheme()): string {
  return theme.color('score-paper').rgba(alpha);
}

export function withAlpha(color: string, alpha: number): string {
  return normalizeColor(color).rgba(alpha);
}

/** Mix in sRGB, preserving the historical hex path and supporting generated HSL voices. */
export function towardPaper(color: string, k: number, target = readTheme().color('score-paper')): string {
  const { r, g, b } = normalizeColor(color);
  const mix = (c: number, p: number) => Math.round(c + (p - c) * k);
  return `rgb(${mix(r, target.r)},${mix(g, target.g)},${mix(b, target.b)})`;
}
export function towardInk(color: string, k: number, target: { r: number; g: number; b: number }): string {
  const { r, g, b } = normalizeColor(color);
  const mix = (c: number, p: number) => Math.round(c + (p - c) * k);
  return `rgb(${mix(r, target.r)},${mix(g, target.g)},${mix(b, target.b)})`;
}

/** The same colour with more light behind it: its channels raised together, k = 1 to where the first one is full. */
export function brighter(color: string, k: number): string {
  const { r, g, b } = normalizeColor(color);
  const raise = 1 + (255 / Math.max(1, r, g, b) - 1) * k;
  return `rgb(${Math.round(r * raise)},${Math.round(g * raise)},${Math.round(b * raise)})`;
}

/**
 * Paper design: the lamp behind the paper seen along a reading line at x -- a faint warm strip with
 * a bell-shaped fall-off to the sides (the same light as the punched roll's, see lantern.ts).
 */
export function readingStrip(ctx: CanvasRenderingContext2D, x: number, top: number, height: number) {
  const theme = readTheme();
  const peak = Number(theme.roles['material-reading-strip-alpha']);
  const reach = 90;
  const g = ctx.createLinearGradient(x - reach, 0, x + reach, 0);
  for (let i = 0; i <= 10; i++) {
    const t = i / 10;
    g.addColorStop(t, theme.color('material-lamp').rgba(Number((peak * Math.exp(-(((t - 0.5) / 0.2) ** 2))).toFixed(4))));
  }
  ctx.fillStyle = g;
  ctx.fillRect(x - reach, top, reach * 2, height);
}

/**
 * Resolves once the bundled faces the canvases draw with are loaded. Canvas text silently falls
 * back to a system font if drawn before its web font arrives -- and the piano roll caches lyric
 * bitmaps, so a fallback-rendered syllable would stick until the next rebuild -- so the first
 * paint of either score view waits on this (with a timeout, so a failed font load never blocks
 * the app).
 */
function canvasFontLoads(theme: ThemeSnapshot): [string, string?][] {
  return [
    [`600 12px ${theme.fonts['canvas-text']}`],
    [`600 11px ${theme.fonts['canvas-mono']}`],
    [`32px ${theme.fonts.music}`, ''],
    [`${Number(theme.roles['weight-mark'])} 12px ${theme.fonts.mark}`, 'A'],
  ];
}
export function canvasFontsLoaded(theme = readTheme()): boolean {
  return !('fonts' in document) || canvasFontLoads(theme).every(([font, text]) => document.fonts.check(font, text));
}
export function canvasFontsReady(theme = readTheme()): Promise<void> {
  if (canvasFontsLoaded(theme)) return Promise.resolve();
  const loads = Promise.all(canvasFontLoads(theme).map(([font, text]) => document.fonts.load(font, text))).then(() => undefined);
  let timer: ReturnType<typeof setTimeout>;
  const timeout = new Promise<void>((resolve) => { timer = setTimeout(resolve, 2500); });
  return Promise.race([loads, timeout]).catch(() => undefined).finally(() => clearTimeout(timer));
}

/** The "?" by a bar number in a ruler (x: its left edge, y: the number's baseline); returns its width. */
export function drawQueryMark(ctx: CanvasRenderingContext2D, x: number, y: number): number {
  ctx.save();
  ctx.fillStyle = QUERY;
  ctx.beginPath();
  ctx.arc(x + 5.5, y - 4, 5.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = INK0;
  ctx.font = `700 9px ${readTheme().fonts['canvas-text']}`;
  ctx.textAlign = 'center';
  ctx.fillText('?', x + 5.5, y - 0.8);
  ctx.restore();
  return 11;
}
