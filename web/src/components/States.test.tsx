import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';

import { ApiError } from '../lib/api';
import { Loaded, Skeleton } from './States';

const query = { data: undefined, error: null, refetch: vi.fn() };

it('explains how to start the service when it cannot be reached', async () => {
  const refetch = vi.fn();
  const error = new ApiError('The forecasting service cannot be reached.', 0);
  render(
    <Loaded query={{ ...query, error, refetch }} skeleton={<Skeleton />}>
      {() => null}
    </Loaded>,
  );
  expect(screen.getByRole('alert')).toHaveTextContent('docker compose up');
  await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
  expect(refetch).toHaveBeenCalledOnce();
});

it('announces loading, then shows the data', () => {
  const { rerender } = render(
    <Loaded query={query} skeleton={<Skeleton />}>
      {(value: string) => value}
    </Loaded>,
  );
  expect(screen.getByRole('status', { name: 'Loading' })).toBeInTheDocument();
  rerender(
    <Loaded query={{ ...query, data: 'Ready' }} skeleton={<Skeleton />}>
      {(value: string) => value}
    </Loaded>,
  );
  expect(screen.getByText('Ready')).toBeInTheDocument();
});
