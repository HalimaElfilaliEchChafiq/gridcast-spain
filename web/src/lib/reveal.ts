/** Scroll a strip sideways until the chosen item is in the middle; the page itself never moves. */
export function reveal(strip: HTMLElement | null, selector: string): void {
  const item = strip?.querySelector<HTMLElement>(selector);
  if (!strip || !item) return;
  const from = strip.getBoundingClientRect();
  const to = item.getBoundingClientRect();
  strip.scrollLeft += to.left + to.width / 2 - (from.left + from.width / 2);
}
