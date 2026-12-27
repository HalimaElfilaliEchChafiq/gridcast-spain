import type { ReactNode } from 'react';

interface FigureProps {
  label: string;
  value: ReactNode;
  unit?: string;
  detail?: ReactNode;
}

/** One number with its unit and what to compare it with. */
export function Figure({ label, value, unit, detail }: FigureProps) {
  return (
    <div className="figure">
      <dt>{label}</dt>
      <dd>
        <span className="figure-value">{value}</span>
        {unit && <span className="figure-unit">{unit}</span>}
      </dd>
      {detail && <dd className="figure-detail">{detail}</dd>}
    </div>
  );
}
