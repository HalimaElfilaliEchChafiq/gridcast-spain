import type { Quality } from './api';
import { dayOfYear } from './format';

type Day = Quality['days'][number];

export interface Run {
  first: Day;
  last: Day;
  look: string;
}

/**
 * Neighbouring days that look the same become one bar: thousands of elements are slow on a phone.
 * An incomplete day keeps its own bar, because its tooltip says how many hours it has.
 */
export function runs(days: Day[]): Run[] {
  const found: Run[] = [];
  for (const day of days) {
    const look = day.status === 'abnormal' && day.expected === 23 ? 'short' : day.status;
    const open = found.at(-1);
    const follows = open?.look === look && dayOfYear(day.day) === dayOfYear(open.last.day) + 1;
    if (follows && look !== 'incomplete') open.last = day;
    else found.push({ first: day, last: day, look });
  }
  return found;
}
