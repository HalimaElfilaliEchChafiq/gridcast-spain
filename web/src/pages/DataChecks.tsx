import { Fragment } from 'react';

import { Figure } from '../components/Figure';
import { Loaded, Skeleton } from '../components/States';
import type { Quality } from '../lib/api';
import { MONTHS, dayOfYear, localDay, percent, shortDay } from '../lib/format';
import { useQuality, useZones } from '../lib/queries';
import { useView } from '../lib/view';

const STATUS = {
  complete: 'complete',
  short: '23-hour day, complete',
  long: '25-hour day, complete',
  abnormal: 'flagged, not used for training',
  incomplete: 'hours missing or frozen at the source, left empty',
} as const;
const MADRID = 'Europe/Madrid';
/** The end of a period is the first instant after it. */
const lastDay = (period: Quality['flagged'][number]) => localDay(period.end, MADRID, -1);

type Day = Quality['days'][number];
interface Run {
  first: Day;
  last: Day;
  look: string;
}

/** Neighbouring days that look the same become one bar: thousands of elements are slow on a phone. */
function runs(days: Day[]): Run[] {
  const found: Run[] = [];
  for (const day of days) {
    const look = day.status === 'abnormal' && day.expected === 23 ? 'short' : day.status;
    const open = found.at(-1);
    if (open?.look === look && dayOfYear(day.day) === dayOfYear(open.last.day) + 1) open.last = day;
    else found.push({ first: day, last: day, look });
  }
  return found;
}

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
              {data.flagged
                .filter((period) => period.start.startsWith(year))
                .map((period) => (
                  <span
                    key={period.start}
                    className="calendar-tag"
                    style={{ gridColumnStart: dayOfYear(lastDay(period)) + 2 }}
                  >
                    {period.reason.split(/:| of the | at /)[0]}
                  </span>
                ))}
              {runs(days).map(({ first, last, look }) => (
                <i
                  key={first.day}
                  className={`is-${look}`}
                  style={{ gridColumn: `${dayOfYear(first.day)} / ${dayOfYear(last.day) + 1}` }}
                  title={
                    first === last
                      ? `${shortDay(first.day)}: ${first.hours} of ${first.expected} hours, ${STATUS[first.status as keyof typeof STATUS]}`
                      : `${shortDay(first.day)} to ${shortDay(last.day)}: ${STATUS[first.status as keyof typeof STATUS]}`
                  }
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
          const changes = (hours: number) => data.days.filter((d) => d.expected === hours).length;
          const missing = data.days.filter((d) => d.hours !== d.expected);
          return (
            <>
              <dl className="figures">
                <Figure
                  label="Complete days"
                  value={data.complete_days.toLocaleString('en-GB')}
                  detail={`${percent((data.complete_days / data.total_days) * 100)} of ${shortDay(data.days[0]?.day ?? '')} to ${shortDay(data.days.at(-1)?.day ?? '')}`}
                />
                <Figure
                  label="Clock changes"
                  value={changes(23) + changes(25)}
                  detail={`${changes(23)} with 23 hours, ${changes(25)} with 25`}
                />
                <Figure
                  label="Flagged as abnormal"
                  value={count('abnormal')}
                  detail="kept, but not learned from"
                />
                <Figure
                  label="Days with gaps"
                  value={missing.length}
                  detail={missing.length > 0 ? 'left empty, listed below' : 'none found'}
                />
              </dl>
              <DayCalendar data={data} />
              <ul className="legend">
                {(Object.keys(STATUS) as (keyof typeof STATUS)[]).map((status) => (
                  <li key={status} className="legend-item">
                    <i className={`swatch-day is-${status}`} />
                    {STATUS[status]}
                    {status === 'incomplete' && missing.length === 0 && ' (none here)'}
                  </li>
                ))}
              </ul>
              <section>
                <h2>Flagged periods</h2>
                <ul className="flagged">
                  {data.flagged.map((period) => (
                    <li key={period.start}>
                      <span>
                        {shortDay(localDay(period.start, MADRID))} to {shortDay(lastDay(period))}
                      </span>
                      <span>{period.reason}</span>
                      <span>{period.source}</span>
                    </li>
                  ))}
                </ul>
                <p className="table-note">
                  Strikes and local outages stay in the training data and in the scores. The
                  backtest names them when they explain a large error.
                </p>
              </section>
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
