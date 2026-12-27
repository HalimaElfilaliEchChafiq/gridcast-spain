import { Component, type ReactNode } from 'react';

import { ErrorNote } from './States';

/** Keeps the numbers of a page on screen when only its chart cannot be loaded or drawn. */
export class ChartBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  override render() {
    if (!this.state.failed) return this.props.children;
    return (
      <ErrorNote
        error={new Error('The chart could not be loaded.')}
        onRetry={() => {
          // The browser remembers a failed script, so only a new page asks for it again.
          window.location.reload();
        }}
      />
    );
  }
}
