import { expect, it } from 'vitest';

import { barScale, heatStep, versusNormalColour } from './scales';

it('gives a small difference the neutral colour', () => {
  expect(versusNormalColour(0.4)).toBe('var(--normal)');
  expect(versusNormalColour(-13)).toBe('var(--below-3)');
  expect(versusNormalColour(13)).toBe('var(--above-3)');
});

it('spreads values over the six heat steps', () => {
  expect([0, 5, 10].map((v) => heatStep(v, 0, 10))).toEqual([1, 4, 6]);
  expect(heatStep(3, 3, 3)).toBe(1);
});

it('cuts one extreme day instead of flattening all the others', () => {
  const usual = Array.from({ length: 364 }, (_, i) => 2 + (i % 5));
  const { high, step } = barScale([...usual, 334]);
  expect(high).toBe(9);
  expect(high / step).toBeLessThanOrEqual(5);
  expect(barScale([...usual, 7]).high).toBe(7);
  expect(barScale([...usual, 12]).high).toBe(12);
  expect(barScale([0]).high).toBe(1);
});
