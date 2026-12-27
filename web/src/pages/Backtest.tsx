import { useEffect, useRef, useState, type CSSProperties } from 'react';

import { barScale, heatStep, HEAT_STEPS } from '../charts/scales';
import { Figure } from '../components/Figure';
import { Picker } from '../components/Picker';
import { Loaded, Skeleton } from '../components/States';
import { isStatic, type Backtest } from '../lib/api';
import { MONTHS, addDays, hour, percent, shortDay, signed } from '../lib/format';
import { useBacktest, useLeaderboard, useZones } from '../lib/queries';
import { reveal } from '../lib/reveal';
import { useView } from '../lib/view';

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const WEEKDAY_NAMES = [
  'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday',
]; // prettier-ignore
const FIRST_KIND = 'Workday';
const GROUP_ORDER = [
  'Winter', 'Spring', 'Summer', 'Autumn', FIRST_KIND, 'Weekend', 'Public holiday',
]; // prettier-ignore
const PERIODS = [
  { value: '365', label: 'All days' },
  { value: '90', label: 'Last 90 days' },
  { value: '30', label: 'Last 30 days' },
];

function HeatMap({ data }: { data: Backtest }) {
  // Steps follow the printed digits, so equal numbers always share a colour.
  const printed = (mape: number) => Number(mape.toFixed(1));
  const values = data.heatmap.map((cell) => printed(cell.mape));
  const low = Math.min(...values);
  const high = Math.max(...values);
  const worst = data.heatmap.reduce((a, b) => (b.mape > a.mape ? b : a));
  const [hovered, setHovered] = useState<Backtest['heatmap'][number] | null>(null);
  const block = useRef<HTMLDivElement>(null);
  useEffect(() => {
    reveal(block.current, '.is-worst');
  }, [data]);
  // A cell of an older answer no longer exists: the readout returns to the hardest hour.
  const cell = data.heatmap.find((c) => c === hovered) ?? worst;
  return (
    <section className="heat-block">
      <div className="section-head">
        <h2>Error by weekday and hour</h2>
        <p aria-live="polite">
          {WEEKDAY_NAMES[cell.weekday]} from {hour(cell.hour)}: <b>{percent(cell.mape, 2)}</b>
          {cell.weekday === worst.weekday && cell.hour === worst.hour && ', the hardest hour'}
        </p>
      </div>
      <div
        ref={block}
        className="heat-scroll"
        role="region"
        aria-label="Error by weekday and hour"
        // On a phone the grid scrolls sideways; only a focusable area scrolls with the keyboard.
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
      >
        <table className="heat">
          <thead>
            <tr>
              <th scope="col">
                <span className="visually-hidden">Weekday</span>
              </th>
              {Array.from({ length: 24 }, (_, h) => (
                <th key={h} scope="col">
                  {String(h).padStart(2, '0')}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {WEEKDAYS.map((name, weekday) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                {Array.from({ length: 24 }, (_, h) => {
                  const item = data.heatmap.find((c) => c.weekday === weekday && c.hour === h);
                  if (!item) return <td key={h} />;
                  const step = heatStep(printed(item.mape), low, high);
                  return (
                    <td
                      key={h}
                      className={`heat-cell heat-${step}${item === cell ? ' is-focus' : ''}${item === worst ? ' is-worst' : ''}`}
                      onMouseEnter={() => {
                        setHovered(item);
                      }}
                    >
                      {item.mape.toFixed(1)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="legend-scale">
        {percent(low)}
        {Array.from({ length: HEAT_STEPS }, (_, i) => (
          <i key={i} className={`heat-${i + 1}`} />
        ))}
        {percent(high)} mean absolute error
        <span className="scroll-cue">Scroll sideways for other hours</span>
      </p>
    </section>
  );
}

/** Horizontal grid lines with their value, drawn behind bars that fill the plot from the bottom. */
function Gridlines({ high, step }: { high: number; step: number }) {
  return Array.from({ length: Math.floor(high / step) }, (_, i) => (i + 1) * step).map((value) => (
    <span
      key={value}
      className="gridline"
      style={{ '--at': value / high } as CSSProperties}
      aria-hidden="true"
    >
      <b>{value}%</b>
    </span>
  ));
}

type Day = Backtest['days'][number];

function barClass(day: Day, worst: Day, high: number) {
  const kind = day.holiday ? 'is-holiday' : '';
  return `${day === worst ? 'is-worst' : kind}${day.mape > high ? ' is-cut' : ''}`;
}

function ErrorTimeline({ data }: { data: Backtest }) {
  const { high, step } = barScale(data.days.map((d) => d.mape));
  const cut = data.days.filter((d) => d.mape > high).length;
  const worst = data.days.reduce((a, b) => (b.mape > a.mape ? b : a));
  return (
    <section>
      <div className="section-head">
        <h2>Error of every day, %</h2>
        <p>
          <span className="holiday-key">
            <i /> public holiday
          </span>
          {cut > 0 && (
            <span className="holiday-key">
              <i className="is-cut" /> above {percent(high)}, cut off
            </span>
          )}
          Worst: {shortDay(worst.day)}, <b>{percent(worst.mape, 2)}</b>
          {(worst.event ?? worst.holiday) &&
            `, ${(worst.event ?? worst.holiday ?? '').toLowerCase()}`}
        </p>
      </div>
      <div
        className="day-bars"
        role="img"
        aria-label={`Daily error from ${shortDay(data.start)} to ${shortDay(data.end)}, worst ${percent(worst.mape, 2)} on ${shortDay(worst.day)}`}
      >
        <Gridlines high={high} step={step} />
        {data.days.map((d) => (
          <i
            key={d.day}
            className={barClass(d, worst, high)}
            style={{ '--size': Math.min(1, d.mape / high) } as CSSProperties}
            title={[`${shortDay(d.day)}: ${percent(d.mape, 2)}`, d.holiday, d.event]
              .filter(Boolean)
              .join(', ')}
          />
        ))}
      </div>
      <p className="axis-months" aria-hidden="true">
        {data.days.map(
          (d, index) =>
            d.day.endsWith('-01') && (
              <span
                key={d.day}
                style={{ insetInlineStart: `${(index / data.days.length) * 100}%` }}
              >
                {MONTHS[Number(d.day.slice(5, 7)) - 1]}
              </span>
            ),
        )}
      </p>
    </section>
  );
}

/** The first and the last bin also hold everything beyond them. */
function binName(centre: number, index: number, bins: number): string {
  if (index === 0) return '10% or more too low';
  return index === bins - 1 ? '10% or more too high' : signed(centre, percent);
}

function Residuals({ data }: { data: Backtest }) {
  const high = Math.max(...data.residuals.map((bin) => bin.share));
  return (
    <section>
      <div className="section-head">
        <h2>Too high or too low, share of hours</h2>
        <p>
          Average bias <b>{signed(data.bias, (v) => percent(v, 2))}</b>
        </p>
      </div>
      <div
        className="histogram"
        role="img"
        aria-label={`Distribution of hourly errors, average ${signed(data.bias, (v) => percent(v, 2))}`}
      >
        <Gridlines high={high} step={5} />
        {data.residuals.map((bin, i) => (
          <i
            key={bin.centre}
            style={{ '--size': bin.share / high } as CSSProperties}
            title={`${binName(bin.centre, i, data.residuals.length)}: ${percent(bin.share)} of hours`}
          />
        ))}
      </div>
      <p className="axis-ends">
        <span>10% or more too low</span>
        <span>exact</span>
        <span>10% or more too high</span>
      </p>
    </section>
  );
}

function Groups({ data }: { data: Backtest }) {
  const high = Math.max(...data.groups.map((group) => group.mape));
  return (
    <section>
      <div className="section-head">
        <h2>Error by season and type of day</h2>
      </div>
      <ul className="bars">
        {GROUP_ORDER.flatMap((label) => data.groups.filter((g) => g.label === label)).map(
          (group) => (
            <li
              key={group.label}
              className={group.label === FIRST_KIND ? 'is-new-group' : undefined}
            >
              <span>{group.label}</span>
              <i style={{ '--size': group.mape / high } as CSSProperties} />
              <b>{percent(group.mape, 2)}</b>
            </li>
          ),
        )}
      </ul>
    </section>
  );
}

export function BacktestPage() {
  const { zone, last, params, update } = useView();
  const model = params.get('model') ?? 'ensemble';
  const asked = params.get('period');
  const period = PERIODS.some((p) => p.value === asked) && asked ? asked : '365';
  const start = period === '365' || !last ? undefined : addDays(last, 1 - Number(period));
  const query = useBacktest(zone, model, start, period === '365' || last !== undefined);
  const zones = useZones();
  const scores = useLeaderboard();
  const score = (key: string) => scores.data?.find((s) => s.zone === zone && s.model === key);
  const naive = score('seasonal_naive_week');
  const operator = score('operator');
  const chosen = score(model);
  const models = (scores.data ?? []).filter(
    // The operator's curve is a reference: it has no stored forecasts to replay.
    (s) => s.zone === zone && s.model !== 'operator',
  );
  const name = zones.data?.find((item) => item.key === zone)?.name ?? zone;

  return (
    <article className="page">
      <title>{`Backtest, ${name} - GridCast Spain`}</title>
      <header className="page-head page-head-tools">
        <div>
          <h1>Backtest, {name}</h1>
          <p>One forecast per day, for days the models had never seen.</p>
        </div>
        <div className="tools">
          <Picker
            label="Model"
            value={model}
            options={models.map((m) => ({ value: m.model, label: m.label }))}
            onChange={(value) => {
              update({ model: value });
            }}
          />
          {!isStatic && (
            <Picker
              label="Period"
              value={period}
              options={PERIODS}
              onChange={(value) => {
                update({ period: value });
              }}
            />
          )}
        </div>
      </header>
      <Loaded query={query} skeleton={<Skeleton className="skeleton-page" />}>
        {(data) => (
          <>
            <dl className="figures">
              <Figure
                label="Mean error"
                value={percent(data.mape, 2)}
                detail={`${shortDay(data.start)} to ${shortDay(data.end)}`}
              />
              {period === '365' && naive && (
                <Figure
                  label="Same hour last week"
                  value={percent(naive.mape, 2)}
                  detail="error of the simple guess"
                />
              )}
              {period === '365' && operator && (
                <Figure
                  label="Grid operator"
                  value={percent(operator.mape, 2)}
                  detail="error of a curve revised during the day"
                />
              )}
              {period === '365' && chosen?.coverage_80 != null && (
                <Figure
                  label="80% range holds"
                  value={percent(chosen.coverage_80)}
                  detail="of all hours"
                />
              )}
              <Figure label="Days replayed" value={data.days.length} detail="one forecast each" />
            </dl>
            <HeatMap data={data} />
            <ErrorTimeline data={data} />
            <div className="columns">
              <Residuals data={data} />
              <Groups data={data} />
            </div>
          </>
        )}
      </Loaded>
    </article>
  );
}
