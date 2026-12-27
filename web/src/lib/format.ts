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

/** Signed value with a real minus sign, so columns line up. */
export function signed(value: number, format: (value: number) => string): string {
  const text = format(Math.abs(value));
  if (/^[0.,%\s]+$/.test(text)) return text;
  return `${value < 0 ? '\u2212' : '+'}${text}`;
}

export function hour(value: number): string {
  return `${String(value).padStart(2, '0')}:00`;
}

function utcNoon(day: string): Date {
  return new Date(`${day}T12:00:00Z`);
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
