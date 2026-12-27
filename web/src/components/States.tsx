import { CircleAlert, RotateCw } from 'lucide-react';
import type { ReactNode } from 'react';

import { ApiError, isStatic } from '../lib/api';

export function Skeleton({ className = '' }: { className?: string }) {
  return <div className={`skeleton ${className}`} aria-hidden="true" />;
}

function advice(offline: boolean): string {
  if (!offline) return 'Choose another day or system, or try again.';
  return isStatic
    ? 'Check your connection, then try again.'
    : 'Check that the stack is running with "docker compose up", then try again.';
}

export function ErrorNote({ error, onRetry }: { error: Error; onRetry: () => void }) {
  const offline = error instanceof ApiError && error.status === 0;
  return (
    <div className="note note-error" role="alert">
      <CircleAlert size={18} aria-hidden="true" />
      <div>
        <p className="note-title">{error.message}</p>
        <p>{advice(offline)}</p>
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
  isPlaceholderData?: boolean;
  refetch: () => unknown;
}

/** Shows a query as skeleton, error or content; an answer to an older question is dimmed. */
export function Loaded<T>({
  query,
  skeleton,
  children,
}: {
  query: Query<T>;
  skeleton: ReactNode;
  children: (data: T) => ReactNode;
}) {
  if (query.data !== undefined) {
    const stale = query.isPlaceholderData === true;
    return (
      <div className={stale ? 'loaded is-stale' : 'loaded'} aria-busy={stale}>
        {children(query.data)}
      </div>
    );
  }
  if (query.error) return <ErrorNote error={query.error} onRetry={() => void query.refetch()} />;
  return (
    <div role="status" aria-label="Loading">
      {skeleton}
    </div>
  );
}
