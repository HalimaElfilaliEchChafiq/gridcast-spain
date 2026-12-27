import { ArrowDown, ArrowUp, CircleCheck } from 'lucide-react';
import { useMemo, useState, type ReactNode } from 'react';

import { Loaded, Skeleton } from '../components/States';
import type { ModelScore } from '../lib/api';
import { decimal, megawatts, percent } from '../lib/format';
import { useLeaderboard, useZones } from '../lib/queries';
import { sortRows, type Sorting } from '../lib/sort';
import { useView } from '../lib/view';

const REFERENCES = new Set(['seasonal_naive_week', 'operator']);

const METER_END = 1.25;

/** Width of the MASE meter; a tick on the track marks the simple guess, 1.00. */
function meter(mase: number): string {
  return `${Math.min(1, mase / METER_END) * 100}%`;
}

function beatsNaive(value: boolean | null): ReactNode {
  if (value === null) return 'reference';
  if (!value) return 'not proven';
  return (
    <span className="yes">
      <CircleCheck size={16} aria-hidden="true" />
      significant
    </span>
  );
}

const NONE = '\u2013';

const COLUMNS: {
  key: Extract<keyof ModelScore, string>;
  title: string;
  cell: (score: ModelScore) => ReactNode;
}[] = [
  {
    key: 'label',
    title: 'Model',
    cell: (score) => (
      <>
        <span className="model-name">{score.label}</span>
        <small>{score.family}</small>
      </>
    ),
  },
  {
    key: 'mase',
    title: 'MASE',
    cell: (score) => (
      <span className="meter">
        <span className={score.mase > METER_END ? 'meter-track is-over' : 'meter-track'}>
          <i style={{ inlineSize: meter(score.mase) }} />
          <u style={{ insetInlineStart: meter(1) }} />
        </span>
        {decimal(score.mase)}
      </span>
    ),
  },
  { key: 'mape', title: 'MAPE', cell: (score) => percent(score.mape, 2) },
  { key: 'mae', title: 'MAE, MW', cell: (score) => megawatts(score.mae) },
  { key: 'rmse', title: 'RMSE, MW', cell: (score) => megawatts(score.rmse) },
  {
    key: 'crps',
    title: 'CRPS, MW',
    cell: (score) => (score.crps === null ? NONE : megawatts(score.crps)),
  },
  {
    key: 'coverage_80',
    title: '80% range holds',
    cell: (score) => (score.coverage_80 === null ? NONE : percent(score.coverage_80)),
  },
  {
    key: 'better_than_naive',
    title: 'Beats last week',
    cell: (score) => beatsNaive(score.better_than_naive),
  },
];

function rowClass(model: string): string | undefined {
  if (model === 'ensemble') return 'is-final';
  return REFERENCES.has(model) ? 'is-reference' : undefined;
}

export function LeaderboardPage() {
  const { zone } = useView();
  const name = useZones().data?.find((item) => item.key === zone)?.name ?? zone;
  const query = useLeaderboard();
  const [sorting, setSorting] = useState<Sorting<ModelScore>>({ key: 'mase', descending: false });
  const rows = useMemo(
    () =>
      sortRows(
        (query.data ?? []).filter((score) => score.zone === zone),
        sorting,
      ),
    [query.data, zone, sorting],
  );

  return (
    <article className="page">
      <title>{`Leaderboard, ${name} - GridCast Spain`}</title>
      <header className="page-head">
        <h1>Leaderboard, {name}</h1>
        <p>
          Every model, same days, same rules. MASE compares each error with repeating last week,
          measured in the years before the test: below 1.00 is better. The grid operator keeps
          revising its curve during the day, so it knows more than the models do.
        </p>
      </header>
      <Loaded query={query} skeleton={<Skeleton className="skeleton-page" />}>
        {() => (
          <>
            {/* A wide table must scroll with the keyboard too. */}
            {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
            <div className="table-scroll" tabIndex={0} role="region" aria-label="Model scores">
              <table className="scores">
                <thead>
                  <tr>
                    {COLUMNS.map((column) => {
                      const active = sorting.key === column.key;
                      const direction = sorting.descending ? 'descending' : 'ascending';
                      const Arrow = sorting.descending ? ArrowDown : ArrowUp;
                      return (
                        <th key={column.key} scope="col" aria-sort={active ? direction : undefined}>
                          <button
                            type="button"
                            onClick={() => {
                              setSorting({
                                key: column.key,
                                descending: active && !sorting.descending,
                              });
                            }}
                          >
                            {column.title}
                            {active && <Arrow size={14} aria-hidden="true" />}
                          </button>
                        </th>
                      );
                    })}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((score) => (
                    <tr key={score.model} className={rowClass(score.model)}>
                      {COLUMNS.map((column) => (
                        <td key={column.key}>{column.cell(score)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="table-note">
              The tick on each bar marks 1.00. CRPS and the 80% range exist only for forecasts
              published with calibrated ranges. A difference is significant at 5% in a
              Diebold-Mariano test.
            </p>
          </>
        )}
      </Loaded>
    </article>
  );
}
