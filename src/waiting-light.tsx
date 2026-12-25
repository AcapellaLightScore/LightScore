import { waitingRecipe } from "./design-system/recipes/shell";

/** Five voices on their way to one another: what is there while the app takes its time (D74). No faces, no picture to load. */
const VOICES = [
  "M4 40C34 30 54 8 84 14s50 14 80 2",
  "M4 41C32 36 56 24 84 27s54 10 80 0",
  "M4 42c30 0 50-4 80-2s52 4 80-2",
  "M4 43c28 4 52 14 80 11s52-8 80-1",
  "M4 44c30 10 52 28 80 23s50-14 80-1",
];
export function WaitingLight() {
  return (
    <svg className={waitingRecipe().root} viewBox="0 0 168 84" fill="none" strokeWidth="1.6" strokeLinecap="round" role="status" aria-label="LightScore">
      {VOICES.map((d, i) => (
        <path key={d} d={d} stroke={`var(--ds-voice-${i + 1})`} className={waitingRecipe().voice} style={{ animationDelay: `calc(${i} * var(--ds-waiting-stagger))` }} />
      ))}
    </svg>
  );
}
