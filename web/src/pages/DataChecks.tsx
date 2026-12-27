import { Fragment } from 'react';

import { Figure } from '../components/Figure';
import { Loaded, Skeleton } from '../components/States';
import type { Quality } from '../lib/api';
import { percent, dayOfYear, shortDay } from '../lib/format';
import { useQuality, useZones } from '../lib/queries';
import { useView } from '../lib/view';

const STATUS = {
  complete: 'complete',
  short: '23-hour day, complete',
  long: '25-hour day, complete',
  abnormal: 'flagged, not used for training',
  incomplete: 'hours missing at the source, left empty',
} as const;
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function DayCalendar({ data }: { data: Quality }) {
  const years = new Map<string, Quality['days']>();
  for (const day of data.days) {
    const year = day.day.slice(0, 4);
    years.set(year, [...(years.get(year) ?? []), day]);
  }
  return (
    <div className="calendar">
      <span />
      <div className="calendar-months" aria-hidden="true">
        {MONTHS.map((month) => (
          <span key={month}>{month}</span>
        ))}
      </div>
      {[...years].map(([year, days]) => {
        const good = days.filter((d) => d.hours === d.expected).length;
        return (
          <Fragment key={year}>
            <span className="calendar-year">{year}</span>
            <div
              className="calendar-row"
              role="img"
              aria-label={`${year}: ${good} of ${days.length} days complete`}
            >
              {days.map((d, i) => (
                <i
                  key={d.day}
                  className={`is-${d.status}`}
                  style={i === 0 ? { gridColumnStart: dayOfYear(d.day) } : undefined}
                  title={`${shortDay(d.day)}: ${d.hours} of ${d.expected} hours, ${STATUS[d.status as keyof typeof STATUS]}`}
                />
              ))}
            </div>
          </Fragment>
        );
      })}
    </div>
  );
}

export function DataChecksPage() {
  const { zone } = useView();
  const query = useQuality(zone);
  const zones = useZones();
  const name = zones.data?.find((item) => item.key === zone)?.name ?? zone;
  return (
    <article className="page">
      <title>{`Data checks, ${name} - GridCast Spain`}</title>
      <header className="page-head">
        <h1>Data checks, {name}</h1>
        <p>
          Every local day must have 23, 24 or 25 hours. A missing hour stays missing; it is never
          replaced by zero.
        </p>
      </header>
      <Loaded query={query} skeleton={<Skeleton className="skeleton-page" />}>
        {(data) => {
          const count = (status: string) => data.days.filter((d) => d.status === status).length;
          const missing = data.days.filter((d) => d.status === 'incomplete');
          return (
            <>
              <dl className="figures">
                <Figure
                  label="Complete days"
                  value={data.complete_days.toLocaleString('en-GB')}
                  detail={`${percent((data.complete_days / data.total_days) * 100, 2)} of ${data.total_days.toLocaleString('en-GB')}`}
                />
                <Figure
                  label="Clock changes"
                  value={count('short') + count('long')}
                  detail={`${count('short')} with 23 hours, ${count('long')} with 25`}
                />
                <Figure
                  label="Flagged as abnormal"
                  value={count('abnormal')}
                  detail="kept, but not learned from"
                />
                <Figure
                  label="Days with gaps"
                  value={missing.length}
                  detail="left empty, listed below"
                />
              </dl>
              <DayCalendar data={data} />
              <ul className="legend">
                {(Object.keys(STATUS) as (keyof typeof STATUS)[]).map((status) => (
                  <li key={status} className="legend-item">
                    <i className={`swatch-day is-${status}`} />
                    {STATUS[status]}
                  </li>
                ))}
              </ul>
              {missing.length > 0 && (
                <details className="gaps">
                  <summary>Days with missing hours</summary>
                  <ul>
                    {missing.map((d) => (
                      <li key={d.day}>
                        {shortDay(d.day)}: {d.hours} of {d.expected} hours
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </>
          );
        }}
      </Loaded>
    </article>
  );
}
