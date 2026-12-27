import { CircleAlert, RotateCw } from 'lucide-react';
import type { ReactNode } from 'react';

import { ApiError } from '../lib/api';

export function Skeleton({ className = '' }: { className?: string }) {
  return <div className={`skeleton ${className}`} aria-hidden="true" />;
}

export function ErrorNote({ error, onRetry }: { error: Error; onRetry: () => void }) {
  const offline = error instanceof ApiError && error.status === 0;
  return (
    <div className="note note-error" role="alert">
      <CircleAlert size={18} aria-hidden="true" />
      <div>
        <p className="note-title">{error.message}</p>
        <p>
          {offline
            ? 'Check that the stack is running with "docker compose up", then try again.'
            : 'Choose another day or system, or try again.'}
        </p>
      </div>
      <button type="button" className="button" onClick={onRetry}>
        <RotateCw size={16} aria-hidden="true" />
        Try again
      </button>
    </div>
  );
}

interface Query<T> {
  data: T | undefined;
  error: Error | null;
  refetch: () => unknown;
}

/** Shows a query as skeleton, error or content, always in the same frame. */
export function Loaded<T>({
  query,
  skeleton,
  children,
}: {
  query: Query<T>;
  skeleton: ReactNode;
  children: (data: T) => ReactNode;
}) {
  if (query.data !== undefined) return <>{children(query.data)}</>;
  if (query.error) return <ErrorNote error={query.error} onRetry={() => void query.refetch()} />;
  return (
    <div role="status" aria-label="Loading">
      {skeleton}
    </div>
  );
}
