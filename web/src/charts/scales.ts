const DIVERGING = [
  { below: -7, name: 'below-3' },
  { below: -4, name: 'below-2' },
  { below: -1.5, name: 'below-1' },
  { below: 1.5, name: 'normal' },
  { below: 4, name: 'above-1' },
  { below: 7, name: 'above-2' },
] as const;

export const DIVERGING_STEPS = [
  { name: 'below-3', label: 'under \u22127%' },
  { name: 'below-2', label: '\u22127 to \u22124%' },
  { name: 'below-1', label: '\u22124 to \u22121.5%' },
  { name: 'normal', label: 'normal' },
  { name: 'above-1', label: '+1.5 to +4%' },
  { name: 'above-2', label: '+4 to +7%' },
  { name: 'above-3', label: 'over +7%' },
] as const;

/** Colour of "forecast against the seasonal normal". */
export function versusNormalColour(value: number): string {
  const step = DIVERGING.find((s) => value < s.below);
  return `var(--${step?.name ?? 'above-3'})`;
}

/** The outermost steps are dark, so text on them has to be light. */
export function needsLightText(value: number): boolean {
  return Math.abs(value) >= 7;
}

export const HEAT_STEPS = 6;

/** Index 1 to 6 of a value inside a range, for the sequential scale. */
export function heatStep(value: number, low: number, high: number): number {
  if (high <= low) return 1;
  const position = (value - low) / (high - low);
  return Math.min(HEAT_STEPS, Math.max(1, Math.floor(position * HEAT_STEPS) + 1));
}
