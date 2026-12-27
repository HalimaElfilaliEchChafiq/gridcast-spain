import { expect, test } from 'vitest';

import { runs } from './runs';

const day = (date: string, status = 'complete', expected = 24, hours = expected) => ({
  day: date,
  hours,
  expected,
  status,
});
const spans = (days: Parameters<typeof runs>[0]) =>
  runs(days).map(({ first, last, look }) => `${first.day} ${last.day} ${look}`);

test('equal neighbours share a bar and a missing day splits it', () => {
  expect(spans([day('2026-03-01'), day('2026-03-02'), day('2026-03-04')])).toEqual([
    '2026-03-01 2026-03-02 complete',
    '2026-03-04 2026-03-04 complete',
  ]);
});

test('each incomplete day keeps its own bar', () => {
  const gaps = [day('2026-03-01', 'incomplete', 24, 23), day('2026-03-02', 'incomplete', 24, 0)];
  expect(runs(gaps).map(({ first }) => first.hours)).toEqual([23, 0]);
});

test('a clock change inside a flagged period stays visible', () => {
  const flagged = [
    day('2020-03-28', 'abnormal'),
    day('2020-03-29', 'abnormal', 23),
    day('2020-03-30', 'abnormal'),
  ];
  expect(runs(flagged).map(({ look }) => look)).toEqual(['abnormal', 'short', 'abnormal']);
});
