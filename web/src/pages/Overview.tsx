import { CalendarDays } from 'lucide-react';
import { Link } from 'react-router';

import { SpainMap } from '../charts/SpainMap';
import { Figure } from '../components/Figure';
import { Loaded, Skeleton } from '../components/States';
import {
  dayStatus,
  energy,
  hour,
  longDay,
  megawatts,
  percent,
  shortDay,
  versusNormal,
} from '../lib/format';
import { useOverview, useZones } from '../lib/queries';
import { useView } from '../lib/view';

const MAIN_SYSTEMS = new Set(['peninsula', 'balearic', 'canary', 'ceuta', 'melilla']);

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
          .sort((a, b) => Math.abs(b.versus_normal ?? 0) - Math.abs(a.versus_normal ?? 0));
        const islands = data.zones.filter(
          (zone) => !MAIN_SYSTEMS.has(zone.key) && zone.key !== 'national',
        );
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
                      detail={`80% range ${megawatts(national.peak_low)} to ${megawatts(national.peak_high)}, hour from ${hour(national.peak_hour)}`}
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
                    <Figure
                      label="Error the day before"
                      value={
                        national.latest_mape === null ? 'Pending' : percent(national.latest_mape)
                      }
                      detail={[
                        national.latest_day && shortDay(national.latest_day),
                        score && `average of the test year ${percent(score.mape)}`,
                      ]
                        .filter(Boolean)
                        .join(', ')}
                    />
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
