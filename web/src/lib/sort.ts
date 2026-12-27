export interface Sorting<T> {
  key: keyof T;
  descending: boolean;
}

function compare(a: unknown, b: unknown): number {
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  return String(a).localeCompare(String(b), 'en');
}

/** Sorts a copy of the rows; empty cells stay at the end in both directions. */
export function sortRows<T>(rows: readonly T[], { key, descending }: Sorting<T>): T[] {
  return [...rows].sort((left, right) => {
    const a = left[key];
    const b = right[key];
    const missing = Number(a === null) - Number(b === null);
    if (missing !== 0) return missing;
    return descending ? compare(b, a) : compare(a, b);
  });
}
