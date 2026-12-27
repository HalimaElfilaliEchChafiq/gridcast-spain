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
    queryFn: async ({ client }) => {
      const answer = await api.overview(day);
      // The newest day is asked for by date right after; it is the same answer.
      if (!day) client.setQueryData(['overview', answer.day], answer);
      return answer;
    },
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

export const useBacktest = (
  zone: string,
  model: string,
  start: string | undefined,
  ready: boolean,
) =>
  useQuery({
    queryKey: ['backtest', zone, model, start],
    queryFn: () => api.backtest(zone, model, start),
    enabled: ready,
    placeholderData: sameZone(zone),
  });

export const useQuality = (zone: string) =>
  useQuery({ queryKey: ['quality', zone], queryFn: () => api.quality(zone) });
