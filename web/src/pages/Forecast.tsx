import { CalendarDays, TriangleAlert } from 'lucide-react';
import { useMemo, useState } from 'react';

import { EChart } from '../charts/EChart';
import { forecastOption, type Layers } from '../charts/forecastOption';
import { Figure } from '../components/Figure';
import { Loaded, Skeleton } from '../components/States';
import { useCompact } from '../lib/compact';
import type { DayForecast } from '../lib/api';
import {
  dayStatus,
  addDays,
  energy,
  hour,
  hourSpan,
  longDay,
  megawatts,
  percent,
} from '../lib/format';
import { useForecast, useZones } from '../lib/queries';
import { useView } from '../lib/view';

function ForecastChart({ day, previous }: { day: DayForecast; previous?: DayForecast }) {
  const hasActual = day.hours.some((point) => point.actual !== null);
  const hasOperator = day.hours.some((point) => point.operator !== null);
  const [layers, setLayers] = useState<Layers>({ actual: true, operator: true });
  const compact = useCompact();
  const option = useMemo(
    () => forecastOption(day, previous, layers, compact),
    [day, previous, layers, compact],
  );
  const toggle = (key: keyof Layers) => {
    setLayers((current) => ({ ...current, [key]: !current[key] }));
  };
  return (
    <section className="chart-block" aria-label="Forecast chart">
      <div className="legend">
        <span className="legend-item">
          <i className="swatch-line forecast" />
          Forecast
        </span>
        <span className="legend-item">
          <i className="swatch-band" />
          50, 80 and 95% ranges
        </span>
        <button
          type="button"
          className="legend-item"
          aria-pressed={layers.actual}
          disabled={!hasActual}
          onClick={() => {
            toggle('actual');
          }}
        >
          <i className="swatch-line actual" />
          Actual demand
        </button>
        <button
          type="button"
          className="legend-item"
          aria-pressed={layers.operator}
          disabled={!hasOperator}
          onClick={() => {
            toggle('operator');
          }}
        >
          <i className="swatch-line operator" />
          {hasOperator ? 'Grid operator forecast' : 'No operator forecast here'}
        </button>
      </div>
      <EChart
        className="chart-forecast"
        option={option}
        label={`Hourly forecast for ${longDay(day.day)}: peak ${megawatts(day.peak)} megawatts at ${hour(day.peak_hour)}`}
      />
    </section>
  );
}

function operatorError(data: DayForecast): string {
  if (data.operator_mape !== null) return percent(data.operator_mape, 2);
  return data.hours.some((point) => point.operator !== null) ? dayError(data, null) : 'None';
}

/** A past day without an error has a gap at the source and will never get one. */
function dayError(data: DayForecast, error: number | null): string {
  if (error !== null) return percent(error, 2);
  return dayStatus(data.day) === 'Past day' ? 'Not available' : 'Pending';
}

function missingHours(data: DayForecast): string {
  if (dayStatus(data.day) !== 'Past day') return 'when the day is complete';
  const gaps = data.hours.filter((point) => point.actual === null).length;
  return `${gaps} of ${data.hours.length} hours missing at the source`;
}

/** The highest hour that was measured, once the whole day is known. */
function actualPeak(data: DayForecast): { actual: number; hour: number } | undefined {
  const known = data.hours.flatMap(({ actual, hour: at }) =>
    actual === null ? [] : [{ actual, hour: at }],
  );
  if (known.length < data.hours.length) return undefined;
  return known.reduce((a, b) => (b.actual > a.actual ? b : a));
}

/** The chart is a drawing; these are the same hours for a screen reader. */
function HoursTable({ data }: { data: DayForecast }) {
  return (
    <div className="visually-hidden">
      <table>
        <caption>Hourly demand in megawatts, {longDay(data.day)}</caption>
        <thead>
          <tr>
            {['Hour', 'Forecast', '80% range', 'Actual', 'Grid operator'].map((head) => (
              <th key={head} scope="col">
                {head}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.hours.map((point, i) => (
            <tr key={point.ts}>
              <th scope="row">
                {hour(point.hour)}
                {data.hours[i - 1]?.hour === point.hour && ', second time'}
              </th>
              <td>{megawatts(point.q50)}</td>
              <td>
                {megawatts(point.q10)} to {megawatts(point.q90)}
              </td>
              <td>{point.actual === null ? 'not known' : megawatts(point.actual)}</td>
              <td>{point.operator === null ? 'none' : megawatts(point.operator)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ForecastPage() {
  const { zone, day, first } = useView();
  const query = useForecast(zone, day);
  const before = day && first && day > first ? addDays(day, -1) : undefined;
  const previous = useForecast(zone, before);
  const zones = useZones();
  const info = zones.data?.find((item) => item.key === zone);

  return (
    <Loaded query={query} skeleton={<Skeleton className="skeleton-page" />}>
      {(data) => {
        const total = energy(data.energy);
        const reached = actualPeak(data);
        const peak = data.hours.find((point) => point.hour === data.peak_hour);
        return (
          <article className="page">
            <title>{`Forecast, ${info?.name ?? zone} - GridCast Spain`}</title>
            <header className="page-head">
              <h1>{info?.name ?? zone}</h1>
              <p>
                {longDay(data.day)}. <b>{dayStatus(data.day)}</b>
                {data.timezone === 'Atlantic/Canary' && ', Canary time, one hour behind Madrid'}
              </p>
              {data.holiday && (
                <p className="flag">
                  <CalendarDays size={16} aria-hidden="true" />
                  {data.holiday}
                </p>
              )}
              {data.abnormal && (
                <p className="flag flag-warning">
                  <TriangleAlert size={16} aria-hidden="true" />
                  {data.abnormal}
                </p>
              )}
            </header>
            <dl className="figures">
              <Figure
                label="Forecast peak"
                value={megawatts(data.peak)}
                unit="MW"
                detail={
                  peak &&
                  `80% range ${megawatts(peak.q10)} to ${megawatts(peak.q90)}, ${hourSpan(data.peak_hour)}`
                }
              />
              {reached ? (
                <Figure
                  label="Actual peak"
                  value={megawatts(reached.actual)}
                  unit="MW"
                  detail={hourSpan(reached.hour)}
                />
              ) : (
                <Figure
                  label="Energy"
                  value={total.value}
                  unit={total.unit}
                  detail="over the day"
                />
              )}
              <Figure
                label="Error on this day"
                value={dayError(data, data.mape)}
                detail={
                  data.mape === null
                    ? missingHours(data)
                    : info && `${percent(info.mape, 2)} on average`
                }
              />
              <Figure
                label="Grid operator error"
                value={operatorError(data)}
                detail={
                  operatorError(data) === 'None' ? 'not published here' : 'revised during the day'
                }
              />
              <Figure
                label="Repeating last week"
                value={dayError(data, data.naive_mape)}
                detail="error of that simple guess"
              />
            </dl>
            <ForecastChart
              day={data}
              previous={
                previous.data?.zone === data.zone && previous.data.day === addDays(data.day, -1)
                  ? previous.data
                  : undefined
              }
            />
            <HoursTable data={data} />
          </article>
        );
      }}
    </Loaded>
  );
}
