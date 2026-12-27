import { keepPreviousData, useQuery } from '@tanstack/react-query';

import { api } from './api';

/** Keeps the last answer on screen while the next one loads, unless the system changes. */
export function sameZone(zone: string) {
  return <T>(data: T | undefined, query?: { queryKey: readonly unknown[] }) =>
    query?.queryKey[1] === zone ? data : undefined;
}

export const useZones = () => useQuery({ queryKey: ['zones'], queryFn: api.zones });

export const useOverview = (day?: string) =>
  useQuery({
    queryKey: ['overview', day ?? 'latest'],
    queryFn: () => api.overview(day),
    placeholderData: keepPreviousData,
  });

export const useForecast = (zone: string, day: string | undefined) =>
  useQuery({
    queryKey: ['forecast', zone, day],
    queryFn: () => api.forecast(zone, day ?? ''),
    enabled: day !== undefined,
    placeholderData: sameZone(zone),
  });

export const useLeaderboard = () =>
  useQuery({ queryKey: ['leaderboard'], queryFn: api.leaderboard });

export const useBacktest = (zone: string, model: string, start?: string, end?: string) =>
  useQuery({
    queryKey: ['backtest', zone, model, start, end],
    queryFn: () => api.backtest(zone, model, start, end),
    placeholderData: sameZone(zone),
  });

export const useQuality = (zone: string) =>
  useQuery({ queryKey: ['quality', zone], queryFn: () => api.quality(zone) });
