import { describe, expect, it } from 'vitest';

import {
  addDays,
  changeOf,
  clock,
  dayOfYear,
  isDay,
  versusNormal,
  energy,
  megawatts,
  percent,
  signed,
} from './format';

describe('numbers', () => {
  it('keeps a decimal only for small systems', () => {
    expect(megawatts(31488.4)).toBe('31,488');
    expect(megawatts(4.64)).toBe('4.6');
  });
  it('writes a small change of a large system without decimals', () => {
    expect(changeOf(39_903)(34.2)).toBe('34');
    expect(changeOf(41)(0.52)).toBe('0.5');
  });
  it('chooses the energy unit by size', () => {
    expect(energy(750_000)).toEqual({ value: '750', unit: 'GWh' });
    expect(energy(98)).toEqual({ value: '98', unit: 'MWh' });
  });
  it('says when there is no seasonal normal', () => {
    expect(versusNormal(null)).toBe('no normal yet');
    expect(versusNormal(2)).toBe('+2.0%');
  });
  it('shows a sign, except for zero', () => {
    expect(signed(-1.24, percent)).toBe('\u22121.2%');
    expect(signed(3, percent)).toBe('+3.0%');
    expect(signed(0.01, percent)).toBe('0.0%');
  });
});

describe('dates', () => {
  it('accepts only real days from the address', () => {
    expect(isDay('2026-02-28')).toBe(true);
    for (const text of ['2026-02-30', '2026-12-', 'abc', '']) expect(isDay(text)).toBe(false);
  });
  it('places a day in its year', () => {
    expect(dayOfYear('2026-01-01')).toBe(1);
    expect(dayOfYear('2024-12-31')).toBe(366);
  });
  it('steps over the clock change and the end of the year', () => {
    expect(addDays('2026-03-28', 2)).toBe('2026-03-30');
    expect(addDays('2025-12-31', 1)).toBe('2026-01-01');
  });
  it('shows island time for island systems', () => {
    expect(clock('2026-01-10T20:00:00Z', 'Europe/Madrid')).toBe('21:00');
    expect(clock('2026-01-10T20:00:00Z', 'Atlantic/Canary')).toBe('20:00');
  });
});
