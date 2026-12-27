import { useSearchParams } from 'react-router';

import { useOverview } from './queries';

export const DEFAULT_ZONE = 'peninsula';

/** The system and day in view live in the address, so every screen can be shared. */
export function useView() {
  const [params, setParams] = useSearchParams();
  const latest = useOverview();
  const zone = params.get('zone') ?? DEFAULT_ZONE;
  const day = params.get('day') ?? latest.data?.last_day;

  const update = (changes: Record<string, string | null>) => {
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        for (const [key, value] of Object.entries(changes)) {
          if (value === null) next.delete(key);
          else next.set(key, value);
        }
        return next;
      },
      { replace: true },
    );
  };
  return {
    zone,
    day,
    first: latest.data?.first_day,
    last: latest.data?.last_day,
    params,
    update,
  };
}
