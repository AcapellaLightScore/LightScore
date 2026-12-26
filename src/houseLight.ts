// The house light of the player (D78). It goes down when music begins, and comes back on its own once
// it has been quiet for a while: a short stop during a rehearsal does not turn on the lights each time.
// What that looks like, and how long the way takes, says house-light.css.

/** The first moments belong to the music: the light goes after the first pictures are drawn (ms). */
const LATE = 150;
/** So long it stays dark after a pause, and after the end (or a stop back to the start). */
const REST = 4500;
const REST_OVER = 1200;
/** So long the hand is still there after it moved. */
const HAND = 2500;

export class HouseLight {
  private timer = 0;
  private next: 'up' | 'down' | null = null;
  private hand = 0;

  constructor(private readonly room: HTMLElement) {
    room.addEventListener('pointermove', (e) => e.pointerType === 'mouse' && this.isDown && this.handMoved(), { passive: true });
  }

  private get isDown() {
    return this.room.dataset.house === 'down';
  }

  /** Music plays, or no longer does. `over`: it is not just held up. */
  playing(on: boolean, over = false) {
    this.turn(on ? 'down' : 'up', on ? LATE : over ? REST_OVER : REST);
  }

  /** The light is on: one leaves the player. */
  up() {
    this.turn('up', 0);
  }

  private turn(to: 'up' | 'down', after: number) {
    if (this.next === to && after) return; // (already on its way)
    clearTimeout(this.timer);
    this.next = null;
    if (this.isDown === (to === 'down')) return;
    const now = () => {
      this.next = null;
      if (to === 'down') this.room.dataset.house = 'down';
      else delete this.room.dataset.house;
    };
    if (!after) return now();
    this.next = to;
    this.timer = window.setTimeout(now, after);
  }

  private handMoved() {
    clearTimeout(this.hand);
    this.room.dataset.hand = '';
    this.hand = window.setTimeout(() => delete this.room.dataset.hand, HAND);
  }
}
