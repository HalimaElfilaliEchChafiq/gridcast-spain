import { lazy, Suspense } from 'react';

import type { CanvasProps } from './Canvas';

const Canvas = lazy(async () => ({ default: (await import('./Canvas')).Canvas }));

/** A chart whose library loads after the text of the page, so a slow phone shows the numbers first. */
export function EChart(props: CanvasProps) {
  return (
    <Suspense fallback={<div className={`skeleton ${props.className ?? ''}`} aria-hidden="true" />}>
      <Canvas {...props} />
    </Suspense>
  );
}
