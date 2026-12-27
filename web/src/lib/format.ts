const whole = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 0 });
const oneDigit = new Intl.NumberFormat('en-GB', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const twoDigits = new Intl.NumberFormat('en-GB', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const SMALL_SYSTEM_MW = 100;
const GIGAWATT_HOUR = 1000;

/** Power with a precision that suits the size of the system. */
export function megawatts(value: number): string {
  return (Math.abs(value) < SMALL_SYSTEM_MW ? oneDigit : whole).format(value);
}

/** A change in power, as precise as the peak it belongs to. */
export function changeOf(peak: number): (value: number) => string {
  return (value) => (peak < SMALL_SYSTEM_MW ? oneDigit : whole).format(value);
}

/** Daily energy: MWh for the islands, GWh for large systems. */
export function energy(megawattHours: number): { value: string; unit: string } {
  return megawattHours >= 10 * GIGAWATT_HOUR
    ? { value: whole.format(megawattHours / GIGAWATT_HOUR), unit: 'GWh' }
    : { value: whole.format(megawattHours), unit: 'MWh' };
}

export function percent(value: number, digits: 1 | 2 = 1): string {
  return `${(digits === 1 ? oneDigit : twoDigits).format(value)}%`;
}

export function decimal(value: number): string {
  return twoDigits.format(value);
}

/** Forecast energy against the seasonal normal; without a year of history there is none. */
export function versusNormal(value: number | null | undefined): string {
  return value === null || value === undefined ? 'no normal yet' : signed(value, percent);
}

/** Signed value with a real minus sign, so columns line up. */
export function signed(value: number, format: (value: number) => string): string {
  const text = format(Math.abs(value));
  if (/^[0.,%\s]+$/.test(text)) return text;
  return `${value < 0 ? '\u2212' : '+'}${text}`;
}

export function hour(value: number): string {
  return `${String(value).padStart(2, '0')}:00`;
}

/** "20:00 to 21:00": demand is an average over the hour. */
export function hourSpan(value: number): string {
  return `${hour(value)} to ${hour((value + 1) % 24)}`;
}

function utcNoon(day: string): Date {
  return new Date(`${day}T12:00:00Z`);
}

/** Tell whether text is a real calendar day such as 2026-02-28. */
export function isDay(text: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return false;
  const date = utcNoon(text);
  return !Number.isNaN(date.getTime()) && date.toISOString().startsWith(text);
}

/** Position of a day in its year, from 1. */
export function dayOfYear(day: string): number {
  return (utcNoon(day).getTime() - utcNoon(`${day.slice(0, 4)}-01-01`).getTime()) / 86_400_000 + 1;
}

export function longDay(day: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(utcNoon(day));
}

export function shortDay(day: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(utcNoon(day));
}

/** Day and month, for places where the year is clear. */
export function dayMonth(day: string | null): string {
  return day === null ? '' : shortDay(day).slice(0, -5);
}

/** Whether a day is past, today or tomorrow in Madrid. */
export function dayStatus(day: string, now = new Date()): string {
  const today = now.toLocaleDateString('sv-SE', { timeZone: 'Europe/Madrid' });
  if (day === today) return 'Today';
  return day > today ? 'Tomorrow' : 'Past day';
}

/** Calendar day of an instant in a time zone, as 2026-02-28. */
export function localDay(instant: string, timezone: string, shift = 0): string {
  return new Date(new Date(instant).getTime() + shift).toLocaleDateString('sv-SE', {
    timeZone: timezone,
  });
}

/** A day as it stands under a chart, such as "Sun 20 Dec". */
export function weekday(day: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC',
  })
    .format(utcNoon(day))
    .replace(',', '');
}

export function clock(instant: string, timezone: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    hour: '2-digit',
    minute: '2-digit',
    timeZone: timezone,
  }).format(new Date(instant));
}

export function addDays(day: string, count: number): string {
  const date = utcNoon(day);
  date.setUTCDate(date.getUTCDate() + count);
  return date.toISOString().slice(0, 10);
}

export const MONTHS = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];
