import { themeRegistry, themePreference, bootstrapTheme } from './design-system/theme/bootstrap';
import { initializeTheme, setThemePreference, systemTheme, subscribeTheme } from './design-system/theme';
// Which look this device shows: night paper, for everyone. There is one look, dark, whatever the
// device's light or dark mode: the light one, parchment, was given up in December 2026 (D55), and
// velvet, the earlier title screens, the gel roll and the Bodoni type after it (D63, D64).
//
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
// Thin compatibility facade; renderers choose typed material strategies from the snapshot.
subscribeTheme(theme => {
  DESIGN_CHOICE = theme.preference === 'system' ? 'auto' : legacyDesign(theme.preference);
  DESIGN = legacyDesign(theme.id);
}, { immediate: true });
