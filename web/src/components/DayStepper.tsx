import { useEffect, useRef } from 'react';
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react';

import { addDays, shortDay } from '../lib/format';
import { useView } from '../lib/view';

export function DayStepper() {
  const { day, first, last, update } = useView();
  // The field keeps what is being typed: a year passes through 0002 and 0020 before 2026.
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (field.current && day) field.current.value = day;
  }, [day]);
  if (!day || !first || !last) return <div className="stepper" />;
  const go = (next: string) => {
    update({ day: next });
  };
  return (
    <div className="stepper">
      <button
        type="button"
        className="icon-button"
        aria-label="Previous day"
        disabled={day <= first}
        onClick={() => {
          go(addDays(day, -1));
        }}
      >
        <ChevronLeft size={18} aria-hidden="true" />
      </button>
      <label className="stepper-day">
        <span className="visually-hidden">Forecast day</span>
        <span aria-hidden="true">{shortDay(day)}</span>
        <CalendarDays size={16} aria-hidden="true" />
        <input
          type="date"
          defaultValue={day}
          ref={field}
          min={first}
          max={last}
          onClick={(event) => {
            event.currentTarget.showPicker();
          }}
          onChange={(event) => {
            const next = event.target.value;
            if (next >= first && next <= last) go(next);
          }}
        />
      </label>
      <button
        type="button"
        className="icon-button"
        aria-label="Next day"
        disabled={day >= last}
        onClick={() => {
          go(addDays(day, 1));
        }}
      >
        <ChevronRight size={18} aria-hidden="true" />
      </button>
    </div>
  );
}
