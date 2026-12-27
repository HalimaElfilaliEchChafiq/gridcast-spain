import { CalendarDays } from 'lucide-react';
import { Link } from 'react-router';

import { SpainMap } from '../charts/SpainMap';
import { Figure } from '../components/Figure';
import { Loaded, Skeleton } from '../components/States';
import type { ZoneOverview } from '../lib/api';
import {
  dayStatus,
  energy,
  hourSpan,
  longDay,
  megawatts,
  percent,
  shortDay,
  versusNormal,
} from '../lib/format';
import { useOverview, useZones } from '../lib/queries';
import { useView } from '../lib/view';

const MAIN_SYSTEMS = new Set(['peninsula', 'balearic', 'canary', 'ceuta', 'melilla']);

function byDifference(a: ZoneOverview, b: ZoneOverview): number {
  return Math.abs(b.versus_normal ?? 0) - Math.abs(a.versus_normal ?? 0);
}

function pending(finished: boolean): string {
  return finished ? 'Not available' : 'Pending';
}

/** The error of the day itself when it is over, otherwise that of the newest finished day. */
function LatestError({
  zone,
  day,
  average,
}: {
  zone: ZoneOverview;
  day: string;
  average: number | undefined;
}) {
  const finished = dayStatus(day) === 'Past day';
  const error = finished ? zone.mape : zone.latest_mape;
  const details = [
    finished && error === null && 'demand is incomplete at the source',
    finished && zone.actual_peak !== null && `actual peak ${megawatts(zone.actual_peak)} MW`,
    !finished && zone.latest_day && shortDay(zone.latest_day),
    average !== undefined && `average of the test year ${percent(average)}`,
  ];
  return (
    <Figure
      label={finished ? 'Error on this day' : 'Latest known error'}
      value={error === null ? pending(finished) : percent(error)}
      detail={details.filter(Boolean).join(', ')}
    />
  );
}

export function OverviewPage() {
  const { day, params } = useView();
  const query = useOverview(day);
  const scores = useZones();
  return (
    <Loaded query={query} skeleton={<Skeleton className="skeleton-page" />}>
      {(data) => {
        const national = data.zones.find((zone) => zone.key === 'national');
        const score = scores.data?.find((zone) => zone.key === 'national');
        const total = national && energy(national.energy);
        const ranked = data.zones
          .filter((zone) => MAIN_SYSTEMS.has(zone.key) && zone.versus_normal !== null)
          .sort(byDifference);
        const islands = data.zones
          .filter((zone) => !MAIN_SYSTEMS.has(zone.key) && zone.key !== 'national')
          .sort(byDifference);
        const link = (zone: string) => {
          const next = new URLSearchParams(params);
          next.set('zone', zone);
          return { pathname: '/forecast', search: next.toString() };
        };
        return (
          <article className="page overview">
            <title>GridCast Spain</title>
            <header className="page-head">
              <h1>{longDay(data.day)}</h1>
              <p>
                <b>{dayStatus(data.day)}.</b> Forecast issued the day before at 10:00, Madrid time.
              </p>
              {data.holiday && (
                <p className="flag">
                  <CalendarDays size={16} aria-hidden="true" />
                  Public holiday: {data.holiday}. The seasonal normal ignores holidays, so expect
                  less demand.
                </p>
              )}
            </header>
            <SpainMap zones={data.zones} />
            <aside className="overview-side">
              {national && total && (
                <section>
                  <h2>Spain</h2>
                  <dl className="figures figures-stack">
                    <Figure
                      label="Peak demand"
                      value={megawatts(national.peak)}
                      unit="MW"
                      detail={`80% range ${megawatts(national.peak_low)} to ${megawatts(national.peak_high)}, ${hourSpan(national.peak_hour)}`}
                    />
                    <Figure
                      label="Energy over the day"
                      value={total.value}
                      unit={total.unit}
                      detail={
                        national.versus_normal === null
                          ? undefined
                          : `${versusNormal(national.versus_normal)} against the seasonal normal`
                      }
                    />
                    <LatestError zone={national} day={data.day} average={score?.mape} />
                  </dl>
                </section>
              )}
              {ranked.length > 0 && (
                <section>
                  <h2>Against normal, largest difference first</h2>
                  <ul className="rank">
                    {ranked.map((zone) => (
                      <li key={zone.key}>
                        <Link to={link(zone.key)}>{zone.name}</Link>
                        <span>{versusNormal(zone.versus_normal)}</span>
                        {zone.key === 'canary' && (
                          <ul>
                            {islands.map((island) => (
                              <li key={island.key}>
                                <Link to={link(island.key)}>{island.name}</Link>
                                <span>{versusNormal(island.versus_normal)}</span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </aside>
          </article>
        );
      }}
    </Loaded>
  );
}
