import { accountStageRecipe, brandRecipe } from "./design-system/recipes/auth";
import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { Lang } from './i18n';
import { layPaper } from './lay-paper';
import { ToggleGroup } from './design-system/react';

export function LanguageToggle({ language, onChange }: { language: Lang; onChange: (language: Lang) => void }) {
  return <div className="language-toggle"><ToggleGroup variant="language" label="Language / Sprache" separator=" · " items={([{ value: 'de', label: 'DE' }, { value: 'en', label: 'EN' }])} value={language} onChange={value => { const next = value as Lang; localStorage.setItem('ai-capella-lang', next); document.documentElement.lang = next; onChange(next); }} /></div>;
}
export function AccountStage({ language, onLanguage, children }: { language: Lang; onLanguage: (language: Lang) => void; children: ReactNode }) {
  useEffect(() => { document.documentElement.lang = language; }, [language]);
  // The page shows itself once everything on it is there: the paper, the faces, the name, the language (D74).
  const [lit, setLit] = useState(false);
  const name = useRef<HTMLHeadingElement>(null);
  const ribbons = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    let stopped = false;
    let stop = () => {};
    const faces = import('./faces').then(({ facesReady }) => facesReady());
    void Promise.all([import('./lightName'), import('./artwork'), layPaper(), faces]).then(([{ lightScoreName }, { animateRibbons }]) => {
      if (stopped || !name.current || !ribbons.current) return;
      const mark = lightScoreName(name.current);
      const stopRibbons = animateRibbons(ribbons.current, (w, h) => ({ voices: 5, x0: -80, x1: w + 80, cy: h * .3, gap: 26, amp: 45, line: 1.4, halo: 9 }), { swarm: true, pace: .72 });
      stop = () => { stopRibbons(); mark.dispose(); };
      void mark.shown.then(() => mark.push());
    }).finally(() => { if (!stopped) setLit(true); });
    return () => { stopped = true; stop(); };
  }, []);
  return <main className={accountStageRecipe().root + (lit ? ' is-lit' : '')}><canvas ref={ribbons} className={accountStageRecipe().ribbons} aria-hidden="true" /><LanguageToggle language={language} onChange={onLanguage} /><div className={accountStageRecipe().content}><h1 ref={name} className={accountStageRecipe().wordmark} aria-label="LightScore"><span className={brandRecipe().script}>Light</span>Score</h1><div className={accountStageRecipe().form}>{children}</div></div></main>;
}
