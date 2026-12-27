import { expect, it } from 'vitest';

import type { DayForecast, HourPoint } from '../lib/api';
import { forecastOption } from './forecastOption';

function day(date: string, issued: string, value: number): DayForecast {
  const hours: HourPoint[] = Array.from({ length: 24 }, (_, hour) => ({
    ts: new Date(Date.parse(`${date}T00:00:00Z`) + (hour - 1) * 3_600_000).toISOString(),
    hour,
    actual: value + hour,
    operator: null,
    temperature: 12,
    q025: value - 30,
    q10: value - 20,
    q25: value - 10,
    q50: value,
    q75: value + 10,
    q90: value + 20,
    q975: value + 30,
  }));
  return {
    zone: 'peninsula',
    day: date,
    issued_at: issued,
    timezone: 'Europe/Madrid',
    holiday: null,
    abnormal: null,
    peak: value,
    peak_hour: 20,
    energy: value * 24,
    mape: 1,
    operator_mape: null,
    naive_mape: 4,
    hours,
  };
}

interface Drawn {
  data: (number | null)[];
  markLine?: { data: { xAxis: number }[] };
}

it('shows nothing of the issue day after the issue time', () => {
  const option = forecastOption(
    day('2026-01-14', '2026-01-13T09:00:00Z', 1000),
    day('2026-01-13', '2026-01-12T09:00:00Z', 900),
    { actual: true, operator: true },
  );
  const series = option['series'] as Drawn[];
  const known = series.find((s) => s.markLine);
  expect(known?.markLine?.data[0]?.xAxis).toBe(10);
  expect(known?.data.slice(0, 10).every((v) => v !== null)).toBe(true);
  expect(known?.data.slice(10).every((v) => v === null)).toBe(true);
});
