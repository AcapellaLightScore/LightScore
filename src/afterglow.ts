/**
 * How brightly a note is lit while the music plays past it: fully while it sounds, then fading out
 * softly instead of going dark from one frame to the next. Standing still, only what lies under the
 * reading line is lit; and what the music didn't play (before a start or a jump) doesn't fade.
 */
export class Afterglow {
  private beat = 0;
  private since = Infinity; // the music has played on from here
  private release = 0;

  /** Once per frame, before asking for levels. `release` is how long the light takes to fade, in beats. */
  frame(beat: number, playing: boolean, release: number) {
    if (!playing) this.since = Infinity;
    else if (this.since === Infinity || beat < this.beat || beat > this.beat + 1) this.since = beat;
    this.beat = beat;
    this.release = release;
  }

  /** 0 (at rest) to 1 (sounding), for a note sounding over [from, to). */
  level(from: number, to: number): number {
    if (this.beat < from) return 0;
    if (this.beat < to) return 1;
    if (to <= this.since || this.beat >= to + this.release) return 0;
    const t = (this.beat - to) / this.release;
    return 1 - t * t * (3 - 2 * t);
  }
}
