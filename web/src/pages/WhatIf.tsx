import * as Slider from '@radix-ui/react-slider';
import * as Switch from '@radix-ui/react-switch';
import { useQuery } from '@tanstack/react-query';
import { RotateCcw } from 'lucide-react';
import { useMemo } from 'react';

import { EChart } from '../charts/EChart';
import { scenarioOption } from '../charts/scenarioOption';
import { Figure } from '../components/Figure';
import { Loaded, Skeleton } from '../components/States';
import { useCompact } from '../lib/compact';
import { api, type Scenario } from '../lib/api';
import { changeOf, longDay, megawatts, percent, signed } from '../lib/format';
import { sameZone, useForecast, useZones } from '../lib/queries';
import { useView } from '../lib/view';

const LIMIT = 8;

function degrees(value: number): string {
  return signed(value, (v) => `${v.toFixed(1)} \u00b0C`);
}

function ScenarioChart({ data, timezone }: { data: Scenario; timezone: string }) {
  const compact = useCompact();
  const option = useMemo(() => scenarioOption(data, timezone, compact), [data, timezone, compact]);
  return (
    <EChart
      className="chart-scenario"
      option={option}
      label={`Scenario against the forecast: evening peak ${signed(data.evening_peak_change, changeOf(Math.max(...data.changed)))} megawatts`}
    />
  );
}

export function WhatIfPage() {
  const { zone, day, params, update } = useView();
  const change = Math.max(-LIMIT, Math.min(LIMIT, Number(params.get('warmer') ?? 0) || 0));
  const zones = useZones();
  const name = zones.data?.find((item) => item.key === zone)?.name ?? zone;
  const forecast = useForecast(zone, day);
  const already = Boolean(forecast.data?.holiday);
  const holiday = !already && params.get('holiday') === '1';
  const query = useQuery({
    queryKey: ['scenario', zone, day, change, holiday],
    queryFn: ({ signal }) =>
      api.scenario({ zone, day: day ?? '', temperature_change: change, holiday }, signal),
    enabled: day !== undefined,
    placeholderData: sameZone(zone),
  });

  return (
    <article className="page">
      <title>{`What if, ${name} - GridCast Spain`}</title>
      <header className="page-head">
        <h1>What if, {name}</h1>
        <p>{day && longDay(day)}</p>
      </header>
      <form
        className="controls"
        onSubmit={(event) => {
          event.preventDefault();
        }}
      >
        <div className="control-slider">
          <span id="warmer-label">Temperature change</span>
          <output>{degrees(change)}</output>
          <Slider.Root
            className="slider"
            min={-LIMIT}
            max={LIMIT}
            step={0.5}
            value={[change]}
            onValueChange={([value]) => {
              update({ warmer: value ? String(value) : null });
            }}
          >
            <Slider.Track className="slider-track">
              <span
                className="slider-fill"
                style={{
                  insetInlineStart: `${50 + (Math.min(change, 0) / LIMIT) * 50}%`,
                  inlineSize: `${(Math.abs(change) / LIMIT) * 50}%`,
                }}
              />
            </Slider.Track>
            <Slider.Thumb
              className="slider-thumb"
              aria-labelledby="warmer-label"
              aria-valuetext={degrees(change)}
            />
          </Slider.Root>
          <span className="slider-ends">
            <span>8 {'\u00b0C'} colder</span>
            <span>no change</span>
            <span>8 {'\u00b0C'} hotter</span>
          </span>
        </div>
        <label className="control-switch" htmlFor="holiday">
          <Switch.Root
            id="holiday"
            className="switch"
            checked={holiday || already}
            disabled={already}
            onCheckedChange={(value) => {
              update({ holiday: value ? '1' : null });
            }}
          >
            <Switch.Thumb className="switch-thumb" />
          </Switch.Root>
          {already ? 'Already a public holiday' : 'Make it a public holiday'}
        </label>
        <button
          type="button"
          className="button"
          disabled={change === 0 && !holiday}
          onClick={() => {
            update({ warmer: null, holiday: null });
          }}
        >
          <RotateCcw size={16} aria-hidden="true" />
          Reset
        </button>
      </form>
      <Loaded query={query} skeleton={<Skeleton className="skeleton-chart" />}>
        {(data) => (
          <>
            <dl className="figures">
              <Figure
                label="Evening peak"
                value={signed(data.evening_peak_change, changeOf(Math.max(...data.changed)))}
                unit="MW"
                detail="between 18:00 and 23:00"
              />
              <Figure
                label="Highest hour"
                value={signed(data.peak_change, changeOf(Math.max(...data.changed)))}
                unit="MW"
                detail={`from ${megawatts(Math.max(...data.base))} to ${megawatts(Math.max(...data.changed))} MW`}
              />
              <Figure
                label="Energy over the day"
                value={signed(data.energy_change, percent)}
                detail="against the forecast"
              />
            </dl>
            <section className="chart-block">
              <div className="legend">
                <span className="legend-item">
                  <i className="swatch-line scenario" />
                  Scenario
                </span>
                <span className="legend-item">
                  <i className="swatch-line forecast" />
                  Forecast
                </span>
                <span className="tag">Model scenario, ranges not recalculated</span>
              </div>
              <ScenarioChart data={data} timezone={forecast.data?.timezone ?? 'Europe/Madrid'} />
            </section>
          </>
        )}
      </Loaded>
    </article>
  );
}
