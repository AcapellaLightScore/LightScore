// The one desk lamp of the repertoire (D78). It hangs over the piece that was opened last, or else over the
// first: there the linen shows its weave, the paper its fibres, and the shadow is long. It stays there while
// the hand is on other booklets. Everything out of its light lies smooth in the house light.

/** How far from its middle the light still reaches another booklet, in CSS px. */
const REACH = 620;
/** Where on the booklet the middle of the light falls. */
const AT = 0.42;

export class DeskLamp {
  private card: HTMLElement | null = null;

  /** `page`: what scrolls, with the cloth as its ground; `table`: the list the pieces lie in. */
  constructor(
    private readonly page: HTMLElement,
    private readonly table: HTMLElement,
  ) {
    const moved = new ResizeObserver(() => this.fall());
    for (const part of page.children) moved.observe(part);
  }

  /** The lamp hangs over `card`; with none, over the head of the page. */
  over(card: HTMLElement | null) {
    if (card !== this.card) {
      this.card?.classList.remove('is-under-lamp');
      card?.classList.add('is-under-lamp');
      this.card = card;
    }
    this.fall();
  }

  /** Finds out again where its light falls: something was moved. */
  fall() {
    const root = document.documentElement.style;
    const page = this.page.getBoundingClientRect();
    if (!page.width) return; // (not in sight)
    if (!this.card?.isConnected) {
      root.removeProperty('--ds-desk-lamp-x');
      root.removeProperty('--ds-desk-lamp-y');
      return;
    }
    const middle = (el: Element, down: number) => {
      const { left, top, width, height } = el.getBoundingClientRect();
      return [left + width / 2, top + height * down] as const;
    };
    const cards = [...this.table.querySelectorAll<HTMLElement>('.song-card')];
    const [x, y] = middle(this.card, AT);
    const near = cards.map((card) => {
      const [cx, cy] = middle(card, AT);
      return Math.max(0, 1 - Math.hypot(cx - x, cy - y) / REACH);
    });
    root.setProperty('--ds-desk-lamp-x', `${Math.round(x - page.left)}px`);
    // (In the index the light lies in the row itself: the sheet covers the cloth.)
    const onCloth = this.card.matches('.ds-library-booklet');
    root.setProperty('--ds-desk-lamp-y', onCloth ? `${Math.round(y - page.top + this.page.scrollTop)}px` : '-100vh');
    cards.forEach((card, i) => {
      card.dataset.near = near[i].toFixed(2); // (for its likeness, booklet.ts)
      card.style.setProperty('--ds-booklet-near', card.dataset.near);
    });
  }
}
