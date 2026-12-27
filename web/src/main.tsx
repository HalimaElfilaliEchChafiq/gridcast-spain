import '@fontsource-variable/schibsted-grotesk';
import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/500.css';
import './styles/tokens.css';
import './styles/app.css';

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { createBrowserRouter, RouterProvider } from 'react-router';

import { Shell } from './components/Shell';
import { Failure, NotFound } from './components/Failure';
import { ApiError } from './lib/api';

const MAX_RETRIES = 2;
const client = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5 * 60_000,
      retry: (count, error) =>
        count < MAX_RETRIES && !(error instanceof ApiError && error.status === 404),
    },
  },
});

const router = createBrowserRouter(
  [
    {
      element: <Shell />,
      errorElement: <Failure />,
      children: [
        {
          index: true,
          lazy: async () => ({ Component: (await import('./pages/Overview')).OverviewPage }),
        },
        {
          path: 'forecast',
          lazy: async () => ({ Component: (await import('./pages/Forecast')).ForecastPage }),
        },
        {
          path: 'backtest',
          lazy: async () => ({ Component: (await import('./pages/Backtest')).BacktestPage }),
        },
        {
          path: 'leaderboard',
          lazy: async () => ({ Component: (await import('./pages/Leaderboard')).LeaderboardPage }),
        },
        {
          path: 'what-if',
          lazy: async () => ({ Component: (await import('./pages/WhatIf')).WhatIfPage }),
        },
        {
          path: 'data',
          lazy: async () => ({ Component: (await import('./pages/DataChecks')).DataChecksPage }),
        },
        { path: '*', element: <NotFound /> },
      ],
    },
  ],
  { basename: import.meta.env.BASE_URL },
);

const root = document.getElementById('root');
if (root) {
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={client}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </StrictMode>,
  );
}
