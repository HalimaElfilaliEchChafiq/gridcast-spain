import { expect, test } from 'vitest';

import type { DayForecast } from './api';
import { scenarioFromFactors } from './scenario';

const day = {
  zone: 'national',
  day: '2025-07-01',
  timezone: 'Europe/Madrid',
  hours: [
    { ts: '2025-07-01T10:00:00Z', q50: 100 },
    { ts: '2025-07-01T18:00:00Z', q50: 200 },
  ],
} as DayForecast;
const factors = { '0': [1, 1], '2': [1, 1.1], '0h': [0.8, 0.9] };
const ask = (temperature_change: number, holiday = false) =>
  scenarioFromFactors(day, factors, {
    zone: 'national',
    day: '2025-07-01',
    temperature_change,
    holiday,
  });

test('nothing changes without a question', () => {
  expect(ask(0).changed).toEqual([100, 200]);
  expect(ask(0).peak_change).toBe(0);
});

test('a temperature between two stored steps is interpolated', () => {
  expect(ask(1).changed[1]).toBeCloseTo(210);
  expect(ask(1).evening_peak_change).toBeCloseTo(10);
});

test('a holiday uses its own factors', () => {
  expect(ask(0, true).changed).toEqual([80, 180]);
  expect(ask(0, true).energy_change).toBeCloseTo(-13.33, 1);
});
