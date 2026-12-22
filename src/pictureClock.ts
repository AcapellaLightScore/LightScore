/**
 * The picture's clock: tells, for a moment on the page's clock, which moment of the audio context's
 * clock is being heard. Not read straight from ctx.currentTime: that advances in steps of an audio
 * buffer (3-20 ms), so the picture would move unevenly. A reading lags its true value by up to one
 * step and never leads it, so the truth is the highest offset between the two clocks seen lately.
 *
 * The clock never jumps to that value, it runs up to 1 % faster or slower until it is there. (It
 * once eased down and jumped back up at every fresh high reading: 2-4 ms, every 15 to 40 frames,
 * seen as a small, regular hitch in otherwise even motion.)
 */
const WINDOW_SEC = 1; // the highest reading of this window and the one before it counts
const MAX_SLEW = 0.01; // how much faster or slower than real time the picture may run
const SETTLE_PER_SEC = 2; // how eagerly a small difference is made up
const RESYNC_SEC = 0.05; // further off than this, the clock is set anew (a stall, a jump)
const DELAY_RESYNC_SEC = 0.02; // another output device, or the singer's own adjustment

export class PictureClock {
  private state: { offset: number; delay: number; at: number; high: number; before: number; since: number } | null = null;

  /** All in seconds: the context's clock and the page's read together, the output delay, and the moment asked for. */
  heardAt(ctxTime: number, pageTime: number, delay: number, at: number): number {
    const reading = ctxTime - pageTime;
    let s = this.state;
    if (!s || Math.abs(reading - s.offset) > RESYNC_SEC) {
      s = this.state = { offset: reading, delay, at: pageTime, high: reading, before: reading, since: pageTime };
      return at + s.offset - s.delay;
    }
    if (pageTime - s.since >= WINDOW_SEC) {
      s.before = s.high;
      s.high = reading;
      s.since = pageTime;
    }
    s.high = Math.max(s.high, reading);
    const dt = Math.max(0, pageTime - s.at);
    s.at = pageTime;
    s.offset += slew(Math.max(s.high, s.before) - s.offset, dt);
    s.delay = Math.abs(delay - s.delay) > DELAY_RESYNC_SEC ? delay : s.delay + slew(delay - s.delay, dt);
    return at + s.offset - s.delay;
  }
}

function slew(error: number, dt: number): number {
  const most = MAX_SLEW * dt;
  return Math.max(-most, Math.min(most, error * Math.min(1, SETTLE_PER_SEC * dt)));
}
