import type { DayForecast, Scenario, ScenarioRequest } from './api';

const STEP = 2;
const EVENING_FROM = 18;
const EVENING_TO = 22;

const highest = (values: number[]) => Math.max(...values);
const sum = (values: number[]) => values.reduce((a, b) => a + b, 0);

/** Answer a what-if question from stored hourly factors, interpolating between temperatures. */
export function scenarioFromFactors(
  day: DayForecast,
  factors: Record<string, number[]>,
  request: ScenarioRequest,
): Scenario {
  const warmer = request.temperature_change;
  const low = Math.floor(warmer / STEP) * STEP;
  const share = (warmer - low) / STEP;
  const suffix = request.holiday ? 'h' : '';
  const below = factors[`${low}${suffix}`] ?? [];
  const above = share > 0 ? (factors[`${low + STEP}${suffix}`] ?? []) : below;
  const base = day.hours.map((h) => h.q50);
  const changed = base.map((v, i) => v * ((below[i] ?? 1) * (1 - share) + (above[i] ?? 1) * share));
  const local = new Intl.DateTimeFormat('en-GB', {
    hour: '2-digit',
    hourCycle: 'h23',
    timeZone: day.timezone,
  });
  const isEvening = (i: number) => {
    const hour = Number(local.format(new Date(day.hours[i]?.ts ?? 0)));
    return hour >= EVENING_FROM && hour <= EVENING_TO;
  };
  const evening = (values: number[]) => highest(values.filter((_, i) => isEvening(i)));
  return {
    zone: day.zone,
    day: day.day,
    hours: day.hours.map((h) => h.ts),
    base,
    changed,
    peak_change: highest(changed) - highest(base),
    energy_change: (sum(changed) / sum(base) - 1) * 100,
    evening_peak_change: evening(changed) - evening(base),
  };
}
