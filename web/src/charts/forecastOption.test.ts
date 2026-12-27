import { expect, it } from 'vitest';

import type { DayForecast, HourPoint } from '../lib/api';
import { forecastOption } from './forecastOption';

function day(date: string, issued: string, value: number, length = 24): DayForecast {
  const summer = date > '2026-03-29' && date <= '2026-10-25';
  const start = Date.parse(`${date}T00:00:00Z`) - (summer ? 2 : 1) * 3_600_000;
  const local = new Intl.DateTimeFormat('en-GB', {
    hour: '2-digit',
    hourCycle: 'h23',
    timeZone: 'Europe/Madrid',
  });
  const hours: HourPoint[] = Array.from({ length }, (_, hour) => ({
    ts: new Date(start + hour * 3_600_000).toISOString(),
    hour: Number(local.format(start + hour * 3_600_000)),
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

interface Tip {
  tooltip: { formatter: (items: { dataIndex: number }[]) => string };
}

it('tells the two hours from 02:00 apart when the clocks go back', () => {
  const long = day('2026-10-25', '2026-10-24T08:00:00Z', 1000, 25);
  expect(long.hours.map((point) => point.hour).slice(0, 5)).toEqual([0, 1, 2, 2, 3]);
  const { tooltip } = forecastOption(long, undefined, {
    actual: true,
    operator: true,
  }) as unknown as Tip;
  expect(tooltip.formatter([{ dataIndex: 2 }])).not.toContain('second time');
  expect(tooltip.formatter([{ dataIndex: 3 }])).toContain('02:00, second time');
});

it('has no hour from 02:00 when the clocks go forward', () => {
  const short = day('2026-03-29', '2026-03-28T09:00:00Z', 1000, 23);
  expect(short.hours.map((point) => point.hour).slice(0, 4)).toEqual([0, 1, 3, 4]);
  const { tooltip } = forecastOption(short, undefined, {
    actual: true,
    operator: true,
  }) as unknown as Tip;
  expect(tooltip.formatter([{ dataIndex: 2 }])).toContain('03:00');
});

it('names a gap at the source for what it is', () => {
  const before = day('2026-01-13', '2026-01-12T09:00:00Z', 900);
  const gap = before.hours.map((point, i) => (i === 3 ? { ...point, actual: null } : point));
  const { tooltip } = forecastOption(
    day('2026-01-14', '2026-01-13T09:00:00Z', 1000),
    { ...before, hours: gap },
    { actual: true, operator: true },
  ) as unknown as Tip;
  expect(tooltip.formatter([{ dataIndex: 3 }])).toContain('Missing at the source');
  expect(tooltip.formatter([{ dataIndex: 15 }])).toContain('Not known when');
});
