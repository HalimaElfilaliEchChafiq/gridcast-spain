import type { EChartsCoreOption } from 'echarts/core';

import type { Scenario } from '../lib/api';
import { clock, megawatts, signed } from '../lib/format';
import { reducedMotion, token } from '../lib/theme';

export function scenarioOption(
  data: Scenario,
  timezone: string,
  compact = false,
  range: { low: number; high: number }[] = [],
): EChartsCoreOption {
  const labels = data.hours.map((hour) => clock(hour, timezone));
  const all = [...data.base, ...data.changed, ...range.flatMap((r) => [r.low, r.high])];
  const low = Math.min(...all);
  const high = Math.max(...all);
  const margin = (high - low) * 0.12;
  const text = { color: token('ink-2'), fontFamily: token('font-data'), fontSize: 12 };
  const base = { type: 'line', symbol: 'none', emphasis: { disabled: true } } as const;
  return {
    animation: !reducedMotion(),
    animationDuration: 200,
    animationDurationUpdate: 200,
    grid: { left: 64, right: 20, top: 34, bottom: 34 },
    tooltip: {
      trigger: 'axis',
      className: 'tip',
      confine: true,
      formatter: (items: { dataIndex: number }[]) => {
        const i = items[0]?.dataIndex ?? 0;
        const before = data.base[i] ?? 0;
        const after = data.changed[i] ?? 0;
        const row = (name: string, value: string) =>
          `<div class="tip-row"><span>${name}</span><b>${value} MW</b></div>`;
        return (
          `<div class="tip-head">${labels[i] ?? ''}</div>` +
          row('Scenario', megawatts(after)) +
          row('Forecast', megawatts(before)) +
          row('Change', signed(after - before, megawatts))
        );
      },
    },
    xAxis: {
      type: 'category',
      data: labels,
      boundaryGap: false,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: token('line') } },
      axisLabel: { ...text, interval: compact ? 5 : 2 },
    },
    yAxis: {
      type: 'value',
      name: 'Demand, MW',
      nameTextStyle: { ...text, align: 'left', padding: [0, 0, 4, -52] },
      min: low - margin,
      max: high + margin,
      axisLabel: {
        ...text,
        showMinLabel: false,
        showMaxLabel: false,
        formatter: (v: number) => megawatts(v),
      },
      splitLine: { lineStyle: { color: token('line') } },
    },
    series: [
      {
        ...base,
        stack: 'range',
        silent: true,
        lineStyle: { opacity: 0 },
        data: range.map((r) => r.low),
      },
      {
        ...base,
        stack: 'range',
        silent: true,
        lineStyle: { opacity: 0 },
        areaStyle: { color: token('band-80') },
        data: range.map((r) => r.high - r.low),
      },
      { ...base, data: data.base, lineStyle: { color: token('forecast'), width: 2 } },
      { ...base, data: data.changed, lineStyle: { color: token('scenario'), width: 3 } },
    ],
  };
}
