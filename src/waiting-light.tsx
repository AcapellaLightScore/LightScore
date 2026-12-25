import { waitingRecipe } from "./design-system/recipes/shell";
import { MARK_LIGHT, MARK_VOICES, markPaths } from "./mark";

const SIZE = 192;
const PATHS = markPaths({ size: SIZE });

/** The app's mark, breathing: what is there while the app takes its time (D74, D75). It needs no face and no picture. */
export function WaitingLight() {
  const r = waitingRecipe();
  return (
    <svg className={r.root} viewBox={`0 0 ${SIZE} ${SIZE}`} role="status" aria-label="LightScore">
      <defs>
        <linearGradient id="waiting-light" gradientUnits="userSpaceOnUse" x1="0" x2={SIZE} y1="0" y2="0">
          {MARK_LIGHT.map(([at, strength]) => (
            <stop key={at} offset={at} stopColor="var(--ds-ribbon-highlight)" stopOpacity={strength} />
          ))}
        </linearGradient>
      </defs>
      <g className={r.mouth}>
        {PATHS.map((d, i) => (
          <g key={d} className={r.voice} style={{ animationDelay: `calc(${i} * var(--ds-waiting-stagger))` }}>
            <path d={d} fill={`var(--ds-voice-${MARK_VOICES[i]})`} />
            <path d={d} fill="url(#waiting-light)" />
          </g>
        ))}
      </g>
    </svg>
  );
}
