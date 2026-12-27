import { useEffect, useRef } from 'react';
import { Link, useLocation } from 'react-router';

import { megawatts, percent, dayMonth, shortDay } from '../lib/format';
import { useOverview } from '../lib/queries';
import { reveal } from '../lib/reveal';
import { useView } from '../lib/view';
import { Skeleton } from './States';
import { Sparkline } from './Sparkline';

const ISLANDS = new Set([
  'gran_canaria',
  'tenerife',
  'lanzarote_fuerteventura',
  'la_palma',
  'la_gomera',
  'el_hierro',
]);
const HIGH_ERROR = 10;
const ZONE_PAGES = ['/forecast', '/backtest', '/leaderboard', '/what-if', '/data'];

/** Navigation and data in one: every system with the shape and peak of the chosen day. */
export function SystemsBoard() {
  const board = useRef<HTMLElement>(null);
  const { zone, day, params } = useView();
  const overview = useOverview(day);
  const { pathname } = useLocation();
  const ready = overview.data !== undefined;
  useEffect(() => {
    reveal(board.current, '.is-active');
  }, [zone, ready]);
  const target = ZONE_PAGES.find((page) => pathname.startsWith(page)) ?? '/forecast';

  return (
    <nav ref={board} className="board" aria-label="Electricity systems">
      <div className="board-head">
        <span>System</span>
        <span>Peak, MW{overview.data && `, ${shortDay(overview.data.day)}`}</span>
      </div>
      {overview.error && !overview.data && (
        <div className="board-note">
          <p>{overview.error.message}</p>
          <Link to={{ pathname: target, search: `zone=${zone}` }}>Show the newest day</Link>
        </div>
      )}
      {overview.data ? (
        <ul>
          {overview.data.zones.map((item) => {
            const next = new URLSearchParams(params);
            next.set('zone', item.key);
            const active = pathname !== '/' && item.key === zone;
            return (
              <li key={item.key}>
                <Link
                  to={{ pathname: target, search: next.toString() }}
                  className={`board-row${active ? ' is-active' : ''}${ISLANDS.has(item.key) ? ' is-nested' : ''}`}
                  aria-current={active ? 'true' : undefined}
                >
                  <span className="board-name">
                    {item.name}
                    <small className={(item.latest_mape ?? 0) > HIGH_ERROR ? 'is-high' : undefined}>
                      {item.latest_mape === null
                        ? 'no actuals yet'
                        : `${percent(item.latest_mape)} error, ${dayMonth(item.latest_day)}`}
                    </small>
                  </span>
                  <Sparkline values={item.shape} />
                  <span className="board-peak">{megawatts(item.peak)}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      ) : (
        !overview.error &&
        Array.from({ length: 12 }, (_, i) => <Skeleton key={i} className="skeleton-row" />)
      )}
    </nav>
  );
}
