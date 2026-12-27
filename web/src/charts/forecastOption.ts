import type { EChartsCoreOption } from 'echarts/core';

import type { DayForecast, HourPoint } from '../lib/api';
import { addDays, clock, megawatts, percent, weekday } from '../lib/format';
import { reducedMotion, token } from '../lib/theme';

export interface Layers {
  actual: boolean;
  operator: boolean;
}

interface Row {
  label: string;
  dayLabel: string;
  /** The second 02:00 of the day on which the clocks go back. */
  repeated?: boolean;
  known: number | null;
  /** The measurement exists, or should exist, when the forecast is issued. */
  past: boolean;
  point: HourPoint | null;
}

const COMPACT_SKIP = 6;
const BANDS = [
  { low: 'q025', high: 'q975', colour: 'band-95' },
  { low: 'q10', high: 'q90', colour: 'band-80' },
  { low: 'q25', high: 'q75', colour: 'band-50' },
] as const;

function escape(text: string): string {
  return text.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
}

function buildRows(day: DayForecast, previous: DayForecast | undefined): Row[] {
  const issued = new Date(day.issued_at).getTime();
  const before = (previous?.hours ?? []).map((point) => ({
    label: clock(point.ts, day.timezone),
    dayLabel: weekday(addDays(day.day, -1)),
    known: new Date(point.ts).getTime() < issued ? point.actual : null,
    past: new Date(point.ts).getTime() < issued,
    point: null,
  }));
  const target = day.hours.map((point, i) => ({
    label: clock(point.ts, day.timezone),
    dayLabel: weekday(day.day),
    repeated: day.hours[i - 1]?.hour === point.hour,
    known: null,
    past: false,
    point,
  }));
  return [...before, ...target];
}

function tooltip(row: Row, layers: Layers): string {
  const line = (name: string, value: string) =>
    `<div class="tip-row"><span>${name}</span><b>${value}</b></div>`;
  const head = `<div class="tip-head">${escape(row.dayLabel)}, ${escape(row.label)}${row.repeated ? ', second time' : ''}</div>`;
  if (!row.point) {
    return row.known === null
      ? `${head}<div class="tip-note">${row.past ? 'Missing at the source' : 'Not known when the forecast was issued'}</div>`
      : head + line('Demand', `${megawatts(row.known)} MW`);
  }
  const p = row.point;
  let body = line('Forecast', `${megawatts(p.q50)} MW`);
  body += line('80% range', `${megawatts(p.q10)} to ${megawatts(p.q90)}`);
  if (layers.actual && p.actual !== null) {
    body += line('Actual', `${megawatts(p.actual)} MW`);
    body += line('Error', percent(Math.abs(p.q50 / p.actual - 1) * 100));
  }
  if (layers.operator && p.operator !== null) {
    body += line('Grid operator', `${megawatts(p.operator)} MW`);
  }
  if (p.temperature !== null) body += line('Temperature', `${p.temperature.toFixed(1)} \u00b0C`);
  return head + body;
}

/** Demand on top, temperature in its own strip below: two units never share an axis. */
export function forecastOption(
  day: DayForecast,
  previous: DayForecast | undefined,
  layers: Layers,
  compact = false,
): EChartsCoreOption {
  // On a phone the early hours of the day before make room for the forecast.
  const rows = buildRows(day, previous).slice(compact && previous ? COMPACT_SKIP : 0);
  const offset = rows.length - day.hours.length;
  const value = (key: keyof HourPoint) =>
    rows.map(({ point }) => {
      const cell = point?.[key];
      return typeof cell === 'number' ? cell : null;
    });
  const labels = rows.map((_, index) => String(index));
  const issuedLabel = clock(day.issued_at, day.timezone);
  const issuedIndex = rows.findIndex((r, i) => i < offset && r.label === issuedLabel);
  const peakIndex = offset + day.hours.findIndex((point) => point.hour === day.peak_hour);
  const everyHours = compact ? 12 : 6;
  const labelled = (row: Row | undefined) =>
    Number((row?.label ?? '').slice(0, 2)) % everyHours === 0;
  const firstLabel = rows.findIndex(labelled);
  const ink = token('ink-2');
  const line = token('line');
  const text = { color: ink, fontFamily: token('font-data'), fontSize: 12 };
  const base = { type: 'line', symbol: 'none', emphasis: { disabled: true } } as const;

  const bands = BANDS.flatMap(({ low, high, colour }) => {
    const lows = value(low);
    const highs = value(high);
    return [
      { ...base, stack: colour, silent: true, lineStyle: { opacity: 0 }, data: lows },
      {
        ...base,
        stack: colour,
        silent: true,
        lineStyle: { opacity: 0 },
        areaStyle: { color: token(colour) },
        data: highs.map((h, i) => {
          const l = lows[i];
          return h === null || l === null || l === undefined ? null : h - l;
        }),
      },
    ];
  });

  const seen = [
    ...rows.map((r) => r.known),
    ...value('q025'),
    ...value('q975'),
    ...(layers.actual ? value('actual') : []),
    ...(layers.operator ? value('operator') : []),
  ].filter((v): v is number => v !== null);
  const lowest = Math.min(...seen);
  const highest = Math.max(...seen);
  const margin = (highest - lowest) * 0.08;

  return {
    animation: !reducedMotion(),
    animationDuration: 240,
    grid: [
      { left: 64, right: 20, top: compact ? 52 : 34, bottom: 146 },
      { left: 64, right: 20, height: 62, bottom: 52 },
    ],
    tooltip: {
      trigger: 'axis',
      className: 'tip',
      confine: true,
      axisPointer: { type: 'line', lineStyle: { color: token('ink-3'), width: 1 } },
      formatter: (items: { dataIndex: number }[]) => {
        const row = rows[items[0]?.dataIndex ?? -1];
        return row ? tooltip(row, layers) : '';
      },
    },
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    xAxis: [
      {
        type: 'category',
        data: labels,
        boundaryGap: false,
        axisLabel: { show: false },
        axisTick: { show: false },
        axisLine: { lineStyle: { color: line } },
      },
      {
        type: 'category',
        gridIndex: 1,
        data: labels,
        boundaryGap: false,
        axisTick: { show: false },
        axisLine: { lineStyle: { color: line } },
        axisLabel: {
          ...text,
          interval: (index: number) => labelled(rows[index]),
          lineHeight: 18,
          formatter: (index: string) => {
            const row = rows[Number(index)];
            if (!row) return '';
            return row.label === '00:00' || Number(index) === firstLabel
              ? `${row.label}\n${row.dayLabel}`
              : row.label;
          },
        },
      },
    ],
    yAxis: [
      {
        type: 'value',
        name: 'Demand, MW',
        nameGap: compact ? 32 : 15,
        nameTextStyle: { ...text, align: 'left', padding: [0, 0, 4, -52] },
        min: lowest - margin,
        max: highest + margin,
        axisLabel: {
          ...text,
          showMinLabel: false,
          showMaxLabel: false,
          formatter: (v: number) => megawatts(v),
        },
        splitLine: { lineStyle: { color: line, width: 1 } },
      },
      {
        type: 'value',
        gridIndex: 1,
        name: 'Temperature forecast, \u00b0C',
        nameTextStyle: { ...text, align: 'left', padding: [0, 0, -2, -52] },
        scale: true,
        splitNumber: 2,
        axisLabel: { ...text, formatter: (v: number) => String(Math.round(v)) },
        splitLine: { lineStyle: { color: line } },
      },
    ],
    series: [
      ...bands,
      {
        ...base,
        data: rows.map((r) => r.known),
        lineStyle: { color: token('actual'), width: 2 },
        z: 4,
        ...(issuedIndex >= 0 && {
          markLine: {
            symbol: 'none',
            silent: true,
            animation: false,
            lineStyle: { color: token('issue'), width: 2, type: 'solid' },
            label: {
              formatter: compact ? `Issued ${issuedLabel}` : `Forecast issued ${issuedLabel}`,
              color: token('issue'),
              fontFamily: token('font-ui'),
              fontWeight: 600,
              fontSize: 13,
              position: 'end',
            },
            data: [{ xAxis: issuedIndex }],
          },
          markArea: {
            silent: true,
            itemStyle: { color: token('issue-soft') },
            label: {
              show: !compact,
              position: 'inside',
              color: token('issue'),
              fontFamily: token('font-ui'),
              fontSize: 13,
            },
            data: [
              [
                { name: 'Rest of the day:\nnot known when issued', xAxis: issuedIndex },
                { xAxis: offset },
              ],
            ],
          },
        }),
      },
      {
        ...base,
        data: value('operator').map((v) => (layers.operator ? v : null)),
        lineStyle: { color: token('operator'), width: 2, type: [6, 5] },
        z: 5,
      },
      {
        ...base,
        data: value('q50'),
        lineStyle: { color: token('forecast'), width: 2.5 },
        markPoint: {
          silent: true,
          animation: false,
          symbol: 'circle',
          symbolSize: 8,
          itemStyle: { color: token('forecast'), borderColor: token('bg'), borderWidth: 2 },
          label: { show: false },
          data: [{ coord: [peakIndex, day.peak] }],
        },
        z: 6,
      },
      {
        ...base,
        data: value('actual').map((v) => (layers.actual ? v : null)),
        lineStyle: { color: token('actual'), width: 2 },
        z: 7,
      },
      {
        ...base,
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: value('temperature'),
        lineStyle: { color: token('temperature'), width: 2 },
      },
    ],
  };
}
