import { scenarioFromFactors } from './scenario';
import type { components } from './schema';

type Schemas = components['schemas'];
export type ZoneInfo = Schemas['ZoneInfo'];
export type Overview = Schemas['Overview'];
export type ZoneOverview = Schemas['ZoneOverview'];
export type DayForecast = Schemas['DayForecast'];
export type HourPoint = Schemas['HourPoint'];
export type ModelScore = Schemas['ModelScore'];
export type Backtest = Schemas['Backtest'];
export type Scenario = Schemas['Scenario'];
export type ScenarioRequest = Schemas['ScenarioRequest'];
export type Quality = Schemas['Quality'];

/** The hosted demo has no server: every answer is a file written by `gridcast export`. */
export const isStatic = import.meta.env.VITE_STATIC === 'true';

const NOT_FOUND = 404;

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

async function read<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError('The forecasting service cannot be reached.', 0);
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    const detail =
      typeof body?.detail === 'string'
        ? body.detail
        : `The service answered with error ${response.status}.`;
    throw new ApiError(detail, response.status);
  }
  try {
    return (await response.json()) as T;
  } catch {
    // Some file hosts answer a missing file with the start page.
    throw new ApiError('This answer is not available.', NOT_FOUND);
  }
}

function url(path: string, file: string): string {
  return isStatic ? `${import.meta.env.BASE_URL}static/${file}.json` : `/api/${path}`;
}

export const api = {
  zones: () => read<ZoneInfo[]>(url('zones', 'zones')),
  overview: (day?: string) =>
    read<Overview>(
      url(day ? `overview?day=${day}` : 'overview', day ? `overview/${day}` : 'overview/latest'),
    ),
  forecast: (zone: string, day: string) =>
    read<DayForecast>(url(`forecast/${zone}?day=${day}`, `forecast/${zone}/${day}`)),
  leaderboard: () => read<ModelScore[]>(url('leaderboard', 'leaderboard')),
  backtest: (zone: string, model: string, start?: string) => {
    const query = new URLSearchParams({ model });
    if (start) query.set('start', start);
    return read<Backtest>(url(`backtest/${zone}?${query.toString()}`, `backtest/${zone}/${model}`));
  },
  quality: (zone: string) => read<Quality>(url(`quality/${zone}`, `quality/${zone}`)),
  scenario: (request: ScenarioRequest, signal: AbortSignal) =>
    isStatic ? storedScenario(request) : askScenario(request, signal),
};

function askScenario(request: ScenarioRequest, signal: AbortSignal): Promise<Scenario> {
  return read<Scenario>('/api/scenario', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
    signal,
  });
}

async function storedScenario(request: ScenarioRequest): Promise<Scenario> {
  const place = `${request.zone}/${request.day}`;
  const [day, factors] = await Promise.all([
    api.forecast(request.zone, request.day),
    read<Record<string, number[]>>(url('', `scenario/${place}`)),
  ]);
  return scenarioFromFactors(day, factors, request);
}
