import { useSyncExternalStore } from 'react';

const NARROW = '(width <= 560px)';

function subscribe(notify: () => void): () => void {
  const query = window.matchMedia(NARROW);
  query.addEventListener('change', notify);
  return () => {
    query.removeEventListener('change', notify);
  };
}

/** True on a phone: charts show fewer labels there. */
export function useCompact(): boolean {
  return useSyncExternalStore(subscribe, () => window.matchMedia(NARROW).matches);
}
