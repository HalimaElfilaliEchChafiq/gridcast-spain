import * as Slider from '@radix-ui/react-slider';
import * as Switch from '@radix-ui/react-switch';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { RotateCcw } from 'lucide-react';
import { useMemo } from 'react';

import { EChart } from '../charts/EChart';
import { scenarioOption } from '../charts/scenarioOption';
import { Figure } from '../components/Figure';
import { Loaded, Skeleton } from '../components/States';
import { useCompact } from '../lib/compact';
import { api, isStatic, type Scenario } from '../lib/api';
import { changeOf, longDay, megawatts, percent, signed } from '../lib/format';
import { useForecast, useZones } from '../lib/queries';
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
  const holiday = params.get('holiday') === '1';
  const zones = useZones();
  const name = zones.data?.find((item) => item.key === zone)?.name ?? zone;
  const forecast = useForecast(zone, day);
  const query = useQuery({
    queryKey: ['scenario', zone, day, change, holiday],
    queryFn: ({ signal }) =>
      api.scenario({ zone, day: day ?? '', temperature_change: change, holiday }, signal),
    enabled: day !== undefined && !isStatic,
    placeholderData: keepPreviousData,
  });

  if (isStatic) {
    return (
      <article className="page">
        <header className="page-head">
          <h1>What if</h1>
          <p>
            Scenarios are computed on request, so they need the full stack. Start it with
            &quot;docker compose up&quot; and open this page there.
          </p>
        </header>
      </article>
    );
  }

  return (
    <article className="page">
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
              <Slider.Range className="slider-range" />
            </Slider.Track>
            <Slider.Thumb
              className="slider-thumb"
              aria-labelledby="warmer-label"
              aria-valuetext={degrees(change)}
            />
          </Slider.Root>
          <span className="slider-ends">
            <span>8 {'\u00b0C'} colder</span>
            <span>8 {'\u00b0C'} hotter</span>
          </span>
        </div>
        <label className="control-switch" htmlFor="holiday">
          <Switch.Root
            id="holiday"
            className="switch"
            checked={holiday}
            onCheckedChange={(value) => {
              update({ holiday: value ? '1' : null });
            }}
          >
            <Switch.Thumb className="switch-thumb" />
          </Switch.Root>
          Make it a public holiday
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
                detail={`now ${megawatts(Math.max(...data.changed))} MW`}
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
                  <i className="swatch-line forecast" />
                  Scenario
                </span>
                <span className="legend-item">
                  <i className="swatch-line muted" />
                  Forecast
                </span>
                <span className="tag">Model scenario, not an observation</span>
              </div>
              <ScenarioChart data={data} timezone={forecast.data?.timezone ?? 'Europe/Madrid'} />
            </section>
          </>
        )}
      </Loaded>
    </article>
  );
}
