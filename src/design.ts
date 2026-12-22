import { themeRegistry, themePreference, bootstrapTheme } from './design-system/theme/bootstrap';
import { initializeTheme, setThemePreference, systemTheme, subscribeTheme } from './design-system/theme';
// Which look this device shows. The default is what the whole choir sees; a device can switch to
// another by opening the app with ?design=samt (or ?logo=1, ?roll=gel), and keeps it until opened
// with the default again (?design=auto). There is one look, dark, whatever the device's light or dark
// mode: the light one, parchment, was given up in December 2026 (D55).
//
// 'samt': velvet ground with slow waves, glass panels, gel notes ("Samt & Glas"; ?design=samt only).
// 'papier': night paper everywhere, vellum overlays, embossed buttons, the punched roll lit from
//           behind, and the title screen's voice lines written by a pen ("Papier & Feder").

/**
 * A choice from the address (?param=value), remembered on this device; asking for the default
 * forgets it again. Falls back to the default wherever storage is unavailable.
 */
export function deviceChoice<T extends string>(param: string, key: string, values: readonly T[], fallback: T): T {
  const valid = (v: string | null): v is T => v !== null && (values as readonly string[]).includes(v);
  try {
    const asked = new URLSearchParams(location.search).get(param);
    if (asked === fallback) localStorage.removeItem(key);
    else if (valid(asked)) localStorage.setItem(key, asked);
    const stored = localStorage.getItem(key);
    return valid(stored) ? stored : fallback;
  } catch {
    return fallback;
  }
}

export type Design = typeof themeRegistry[number]['aliases'][number];
/** What a device chose for its look: 'auto' (everyone's) is night paper. */
export type DesignChoice = 'auto' | Design;
const appearance = typeof document === 'undefined' ? undefined : bootstrapTheme();
initializeTheme();
export function legacyDesign(id: string): Design {
  const theme = themeRegistry.find(theme => theme.id === id) ?? themeRegistry[0];
  return theme.aliases[0];
}
export let DESIGN_CHOICE: DesignChoice = !appearance || appearance.preference === 'system' ? 'auto' : legacyDesign(appearance.preference);
export function systemDesign(): Design { return legacyDesign(systemTheme()); }
export let DESIGN: Design = appearance ? legacyDesign(appearance.id) : 'papier';
/** Preferences apply at the repertoire boundary; renderer resources follow snapshot revisions. */
export function setDesignChoice(next: DesignChoice) {
  return setThemePreference(themePreference(next));
}
export let PAPER_DESIGN = DESIGN === 'papier';

/** The two drafts of the pen-written title animation (see artwork.ts drawPenRibbons); '2' was chosen. */
export type LogoDraft = '1' | '2';
export const LOGO_DRAFT: LogoDraft = deviceChoice('logo', 'ai-capella-logo', ['1', '2'] as const, '2');

/**
 * The title screen of the paper design (default; ?start=heute brings back the earlier one): the
 * voice lines as figures of light drawn toward a click, the name written in ink floating over the
 * paper, the choices embossed paper tabs.
 */
const START_CHOICE = appearance?.start ?? 'neu';
export const START_DRAFT = START_CHOICE !== 'heute';
/**
 * Draft (?start=zeile): "Die erste Zeile" -- instead of the swaying voice lines, a staff ruled across
 * the paper, "Score" set into it, "Light" written across it by the pen of light with the reading
 * line following, the five lines taking on the voices' colours (titleStaff.ts).
 */
export const START_STAFF = START_CHOICE === 'zeile';
/**
 * Draft (?start=buehne): "Die Bühne" -- black paper, "Score" alone in the dark until a spotlight
 * comes on and "Light" lights up in it, dust in the beam, the staff and the voices lit after
 * (titleStage.ts).
 */
export const START_STAGE = START_CHOICE === 'buehne';

/**
 * The faces from Font Revival (assets/fonts/revival), everyone's since October 2026 -- headings in
 * Baltimore Title, song titles in Modern Antique, rehearsal letters in Baltimore Bold, text and
 * controls in Atkinson Hyperlegible, the "Score" of the name in Baltimore Black Slope (tokens.css).
 * ?schrift=bodoni brings back the earlier ones (Bodoni Moda, Atkinson Hyperlegible) on a device
 * ('heute' as it was called while the new ones were a test), ?schrift=neu the new ones.
 */
export let REVIVAL_TYPE = appearance?.revival ?? true;

// Thin compatibility facade; renderers choose typed material strategies from the snapshot.
subscribeTheme(theme => {
  DESIGN_CHOICE = theme.preference === 'system' ? 'auto' : legacyDesign(theme.preference);
  DESIGN = legacyDesign(theme.id);
  PAPER_DESIGN = theme.material.surface === 'paper';
  REVIVAL_TYPE = theme.type === 'revival';
}, { immediate: true });
