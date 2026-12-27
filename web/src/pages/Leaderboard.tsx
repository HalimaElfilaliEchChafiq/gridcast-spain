import { ArrowDown, ArrowUp, CircleCheck } from 'lucide-react';
import { useMemo, useState, type ReactNode } from 'react';

import { Picker } from '../components/Picker';
import { Loaded, Skeleton } from '../components/States';
import type { ModelScore } from '../lib/api';
import { decimal, megawatts, percent } from '../lib/format';
import { useLeaderboard, useZones } from '../lib/queries';
import { sortRows, type Sorting } from '../lib/sort';
import { useView } from '../lib/view';

const REFERENCES = new Set(['seasonal_naive_week', 'operator']);

/** Width of the MASE meter: the full track stands for the simple guess, 1.00. */
function meter(mase: number): string {
  return `${Math.min(100, mase * 100)}%`;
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
        <span className="meter-track">
          <i style={{ inlineSize: meter(score.mase) }} />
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
    cell: (score) => (score.crps === null ? 'n/a' : megawatts(score.crps)),
  },
  {
    key: 'coverage_80',
    title: '80% range holds',
    cell: (score) => (score.coverage_80 === null ? 'n/a' : percent(score.coverage_80)),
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
  const { zone, update } = useView();
  const query = useLeaderboard();
  const zones = useZones();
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
      <title>Leaderboard - GridCast Spain</title>
      <header className="page-head page-head-tools">
        <div>
          <h1>Leaderboard</h1>
          <p>
            Every model, same days, same rules. MASE 1.00 equals the simple guess that tomorrow
            looks like last week; lower is better. The grid operator keeps revising its curve during
            the day, so it knows more than the models do.
          </p>
        </div>
        <div className="tools">
          <Picker
            label="System"
            value={zone}
            options={(zones.data ?? []).map((z) => ({ value: z.key, label: z.name }))}
            onChange={(value) => {
              update({ zone: value });
            }}
          />
        </div>
      </header>
      <Loaded query={query} skeleton={<Skeleton className="skeleton-page" />}>
        {() => (
          // A wide table must scroll with the keyboard too.
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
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
        )}
      </Loaded>
    </article>
  );
}
