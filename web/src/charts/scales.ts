const DIVERGING = [
  { below: -12, name: 'below-3' },
  { below: -6, name: 'below-2' },
  { below: -2, name: 'below-1' },
  { below: 2, name: 'normal' },
  { below: 6, name: 'above-1' },
  { below: 12, name: 'above-2' },
] as const;

export const DIVERGING_STEPS = [
  { name: 'below-3', label: 'under \u221212%' },
  { name: 'below-2', label: '\u221212 to \u22126%' },
  { name: 'below-1', label: '\u22126 to \u22122%' },
  { name: 'normal', label: 'normal' },
  { name: 'above-1', label: '+2 to +6%' },
  { name: 'above-2', label: '+6 to +12%' },
  { name: 'above-3', label: 'over +12%' },
] as const;

/** Colour of "forecast against the seasonal normal". */
export function versusNormalColour(value: number): string {
  const step = DIVERGING.find((s) => value < s.below);
  return `var(--${step?.name ?? 'above-3'})`;
}

/** The outermost steps are dark, so text on them has to be light. */
export function needsLightText(value: number): boolean {
  return Math.abs(value) >= 12;
}

export const HEAT_STEPS = 6;

/** Index 1 to 6 of a value inside a range, for the sequential scale. */
export function heatStep(value: number, low: number, high: number): number {
  if (high <= low) return 1;
  const position = (value - low) / (high - low);
  return Math.min(HEAT_STEPS, Math.max(1, Math.floor(position * HEAT_STEPS) + 1));
}
