import { expect, it } from 'vitest';

import { heatStep, versusNormalColour } from './scales';

it('gives a small difference the neutral colour', () => {
  expect(versusNormalColour(0.4)).toBe('var(--normal)');
  expect(versusNormalColour(-13)).toBe('var(--below-3)');
  expect(versusNormalColour(13)).toBe('var(--above-3)');
});

it('spreads values over the six heat steps', () => {
  expect([0, 5, 10].map((v) => heatStep(v, 0, 10))).toEqual([1, 4, 6]);
  expect(heatStep(3, 3, 3)).toBe(1);
});
