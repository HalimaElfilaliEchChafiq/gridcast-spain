/** The shape of one day; decorative, the numbers stand next to it. */
export function Sparkline({ values }: { values: number[] }) {
  const width = 64;
  const height = 22;
  const low = Math.min(...values);
  const range = Math.max(...values) - low || 1;
  const points = values
    .map((v, i) => {
      const x = (i / (values.length - 1)) * width;
      const y = height - 2 - ((v - low) / range) * (height - 4);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      <polyline points={points} fill="none" stroke="var(--forecast)" strokeWidth="1.5" />
    </svg>
  );
}
