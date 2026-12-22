/**
 * Who sings which voice of a piece and how it sounds, chosen per piece on this device and sent with
 * the singing's job (voice-training/render_service.py: `voices`, `style`, `styles`).
 */

/** How singing can be coloured, each -1..1, 0 = as the voice sings by itself. In the order shown. */
export const STYLES = ['breath', 'tension', 'power', 'tone', 'consonants', 'expression'] as const;
export type StyleName = (typeof STYLES)[number];
export type Style = Partial<Record<StyleName, number>>;

/** The steps offered. Expression has no more than its own: only towards straighter notes. */
export const styleSteps = (name: StyleName): number[] => (name === 'expression' ? [-1, -0.5, 0] : [-1, -0.5, 0, 0.5, 1]);

export interface SingingSetup {
  /** Part id -> voice id; a part not named gets the voice its notes suit best. */
  voices?: Record<string, string>;
  /** The whole piece. */
  style?: Style;
  /** Part id -> its own values, in place of the piece's (0 too: this voice as it is). */
  styles?: Record<string, Style>;
}

/** A singer the render service has. */
export interface SingingVoice { id: string; name: string; styles?: StyleName[] }

const sorted = <T,>(o: Record<string, T>): Record<string, T> => Object.fromEntries(Object.entries(o).sort(([a], [b]) => (a < b ? -1 : 1)));
const styleOf = (raw: unknown, keepZero: boolean): Style => {
  const out: Style = {};
  for (const name of STYLES) {
    const v = (raw as Style | undefined)?.[name];
    if (typeof v === 'number' && v >= -1 && v <= 1 && (v !== 0 || keepZero)) out[name] = v;
  }
  return out;
};

/** The setup without what changes nothing, always in the same order (it is part of the singing's key). */
export function cleanSetup(raw: SingingSetup | undefined | null): SingingSetup | undefined {
  if (!raw || typeof raw !== 'object') return undefined;
  const voices = Object.fromEntries(Object.entries(raw.voices ?? {}).filter(([, v]) => typeof v === 'string' && v));
  const style = styleOf(raw.style, false);
  const styles: Record<string, Style> = {};
  for (const [part, own] of Object.entries(raw.styles ?? {})) {
    const kept = Object.fromEntries(Object.entries(styleOf(own, true)).filter(([name, v]) => v !== (style[name as StyleName] ?? 0)));
    if (Object.keys(kept).length) styles[part] = kept;
  }
  const out: SingingSetup = {
    ...(Object.keys(voices).length ? { voices: sorted(voices) } : {}),
    ...(Object.keys(style).length ? { style } : {}),
    ...(Object.keys(styles).length ? { styles: sorted(styles) } : {}),
  };
  return Object.keys(out).length ? out : undefined;
}

const KEY = 'ai-capella-singing-setup';
function all(): Record<string, SingingSetup> {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(KEY) || '{}');
    return stored && typeof stored === 'object' ? (stored as Record<string, SingingSetup>) : {};
  } catch {
    return {};
  }
}
export const singingSetup = (songId: string): SingingSetup | undefined => cleanSetup(all()[songId]);
export function saveSingingSetup(songId: string, setup: SingingSetup) {
  const stored = all(), clean = cleanSetup(setup);
  if (clean) stored[songId] = clean;
  else delete stored[songId];
  localStorage.setItem(KEY, JSON.stringify(stored));
}
