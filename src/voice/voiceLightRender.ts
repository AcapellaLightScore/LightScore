/**
 * Drawing the voice light (D54) on the piano roll: the singer's own light, the one light in front of
 * the paper that the singer brings. At the reading line a small light at the pitch sung -- a hot core
 * in a halo of the voice's colour, as bright as the voice is loud. Behind it the trace: for a moment
 * it glows on (an afterglow, as the lamp's light lingers on paper), then it stays as a thin line in
 * the voice's colour, to read back afterwards where the tones were. Notes sung in tune are lit from
 * the front: the singer's light falls into them.
 *
 * Everything is a theme role (score-voice-light-*), and the light composes the theme's own way
 * (added on the dark papers, printed as ink on parchment).
 */
import { normalizeColor, type Color } from '../design-system/theme/color';
import type { ThemeSnapshot } from '../design-system/theme';
import type { TracePoint, VoiceTrace } from './trace';

export type VoiceLightFrame = {
  trace: VoiceTrace;
  /** The sung voice's colour; null draws the light in the theme's core colour alone. */
  color: string | null;
  theme: ThemeSnapshot;
  beatToX: (beat: number) => number;
  /** Content-area y of the middle of a pitch row, for a fractional MIDI pitch. */
  pitchY: (midi: number) => number;
  readingX: number;
  readingBeat: number;
  playing: boolean;
  secPerBeat: number;
  width: number;
  height: number;
  rowHeight: number;
};

const colors = new Map<string, Color>();
function color(css: string): Color {
  let c = colors.get(css);
  if (!c) {
    c = normalizeColor(css);
    colors.set(css, c);
  }
  return c;
}

/** The visible part of the trace as pixel points, thinned to about one per pixel. */
function visible(f: VoiceLightFrame, fromBeat: number): { x: number; y: number; level: number; beat: number }[][] {
  const out: { x: number; y: number; level: number; beat: number }[][] = [];
  const stretches = f.trace.stretches;
  for (let s = stretches.length - 1; s >= 0; s--) {
    const pts: TracePoint[] = stretches[s];
    if (pts[pts.length - 1].beat < fromBeat) break;
    let lo = 0;
    let hi = pts.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (pts[mid].beat < fromBeat) lo = mid + 1;
      else hi = mid;
    }
    const line: { x: number; y: number; level: number; beat: number }[] = [];
    let lastX = -Infinity;
    let lastY = -Infinity;
    for (let i = Math.max(0, lo - 1); i < pts.length; i++) {
      const p = pts[i];
      const x = f.beatToX(p.beat);
      const y = f.pitchY(p.midi);
      if (Math.abs(x - lastX) < 1 && Math.abs(y - lastY) < 1 && i < pts.length - 1) continue;
      line.push({ x, y, level: p.level, beat: p.beat });
      lastX = x;
      lastY = y;
    }
    if (line.length > 1) out.unshift(line);
  }
  return out;
}

/** A soft line through the points: quadratic curves through their midpoints. */
function path(ctx: CanvasRenderingContext2D, line: { x: number; y: number }[]) {
  ctx.moveTo(line[0].x, line[0].y);
  for (let i = 1; i < line.length - 1; i++) {
    const p = line[i];
    const q = line[i + 1];
    ctx.quadraticCurveTo(p.x, p.y, (p.x + q.x) / 2, (p.y + q.y) / 2);
  }
  const last = line[line.length - 1];
  ctx.lineTo(last.x, last.y);
}

export function drawVoiceLight(ctx: CanvasRenderingContext2D, f: VoiceLightFrame) {
  const roles = f.theme.roles;
  const core = f.theme.color('score-voice-light-core');
  const tint = f.color ? color(f.color) : core;
  const shade = f.theme.color('score-row-shadow');
  const traceAlpha = Number(roles['score-voice-light-trace-alpha']);
  const glowAlpha = Number(roles['score-voice-light-glow-alpha']);
  const haloAlpha = Number(roles['score-voice-light-halo-alpha']);
  const afterglow = Number(roles['score-voice-light-afterglow']);
  const composite = f.theme.material.composite as GlobalCompositeOperation;
  const fromBeat = f.readingBeat - (f.readingX + 24) / Math.max(1e-6, f.beatToX(f.readingBeat + 1) - f.readingX);
  const lines = visible(f, fromBeat);
  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  // The lasting line: where the voice went, in its colour -- on a fine shadow, so it still reads
  // where it runs through a note of the same colour.
  if (lines.length) {
    ctx.beginPath();
    for (const line of lines) path(ctx, line);
    ctx.strokeStyle = shade.rgba(traceAlpha * 0.55);
    ctx.lineWidth = 3.4;
    ctx.stroke();
    ctx.strokeStyle = tint.rgba(traceAlpha);
    ctx.lineWidth = 1.8;
    ctx.stroke();
  }
  // The afterglow, fading toward the past: a wide soft glow and a hot core near the light.
  if (f.playing && lines.length) {
    const reachBeats = afterglow / Math.max(0.05, f.secPerBeat);
    const x0 = f.beatToX(f.readingBeat - reachBeats);
    const x1 = f.readingX;
    if (x1 - x0 > 2) {
      // Only the last seconds glow: each stretch cut to them (a long stretch would otherwise be
      // stroked whole, its faded part included, every frame).
      const recent: { x: number; y: number }[][] = [];
      for (const l of lines) {
        if (l[l.length - 1].x < x0) continue;
        let i = 0;
        while (i < l.length - 1 && l[i + 1].x < x0) i++;
        if (l.length - i > 1) recent.push(i ? l.slice(i) : l);
      }
      if (recent.length) {
        const fade = (c: Color, alpha: number) => {
          const g = ctx.createLinearGradient(x0, 0, x1, 0);
          g.addColorStop(0, c.rgba(0));
          g.addColorStop(0.55, c.rgba(alpha * 0.25));
          g.addColorStop(0.85, c.rgba(alpha * 0.6));
          g.addColorStop(1, c.rgba(alpha));
          return g;
        };
        ctx.globalCompositeOperation = composite;
        const wide = Math.max(6, Math.min(16, f.rowHeight * 0.6));
        ctx.beginPath();
        for (const line of recent) path(ctx, line);
        ctx.strokeStyle = fade(tint, glowAlpha);
        ctx.lineWidth = wide * 0.7;
        ctx.stroke();
        // The core in the voice's own colour, laid on (not added): it must read even where it crosses
        // the white-hot note at the reading line.
        ctx.globalCompositeOperation = 'source-over';
        ctx.strokeStyle = fade(tint, 0.95);
        ctx.lineWidth = 2.2;
        ctx.stroke();
        ctx.strokeStyle = fade(core, 0.6);
        ctx.lineWidth = 0.8;
        ctx.stroke();
      }
    }
  }
  // The light itself, at the reading line.
  const live = f.trace.live;
  if (live && live.midi > 0) {
    const y = f.pitchY(live.midi);
    if (y > -40 && y < f.height + 40) {
      const level = Math.max(0.25, Math.min(1, live.level));
      const halo = Math.max(12, Math.min(30, f.rowHeight * 1.5)) * (0.7 + 0.5 * level);
      ctx.globalCompositeOperation = composite;
      const g = ctx.createRadialGradient(f.readingX, y, 0, f.readingX, y, halo);
      g.addColorStop(0, tint.rgba(haloAlpha * level));
      g.addColorStop(0.35, tint.rgba(haloAlpha * level * 0.45));
      g.addColorStop(1, tint.rgba(0));
      ctx.fillStyle = g;
      ctx.fillRect(f.readingX - halo, y - halo, halo * 2, halo * 2);
      ctx.globalCompositeOperation = 'source-over';
      // The bead of light: a hot core in a ring of the voice's colour, edged by a fine shadow, so it
      // stands out on the dark paper and on the lit note alike.
      const r = 3.6 + 2.6 * level;
      ctx.beginPath();
      ctx.arc(f.readingX, y, r + 1.6, 0, Math.PI * 2);
      ctx.strokeStyle = shade.rgba(0.6);
      ctx.lineWidth = 1.4;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(f.readingX, y, r, 0, Math.PI * 2);
      const c = ctx.createRadialGradient(f.readingX - r * 0.25, y - r * 0.3, 0, f.readingX, y, r);
      c.addColorStop(0, core.rgba(1));
      c.addColorStop(0.55, core.rgba(0.95));
      c.addColorStop(1, tint.rgba(1));
      ctx.fillStyle = c;
      ctx.fill();
      ctx.strokeStyle = tint.rgba(1);
      ctx.lineWidth = 2;
      ctx.stroke();
    }
  }
  ctx.restore();
}

/** A note sung in tune, lit from the front: the singer's light falls into it. */
export function drawHitNote(ctx: CanvasRenderingContext2D, theme: ThemeSnapshot, voiceColor: string, x: number, y: number, w: number, h: number) {
  const tint = color(voiceColor);
  const core = theme.color('score-voice-light-core');
  const alpha = Number(theme.roles['score-voice-light-hit-alpha']);
  const r = Math.min(h / 2, 6);
  ctx.save();
  ctx.globalCompositeOperation = theme.material.composite as GlobalCompositeOperation;
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, r);
  ctx.lineWidth = 6;
  ctx.strokeStyle = tint.rgba(alpha * 0.22);
  ctx.stroke();
  ctx.fillStyle = tint.rgba(alpha * 0.38);
  ctx.fill();
  ctx.lineWidth = 1.2;
  ctx.strokeStyle = core.rgba(alpha);
  ctx.stroke();
  ctx.restore();
}
