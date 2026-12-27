import { defineConfig } from '@playwright/test';

const PORT = 6107;

/** Accessibility checks of every component story, on the built Storybook. */
export default defineConfig({
  testDir: 'e2e-stories',
  fullyParallel: true,
  workers: 3,
  forbidOnly: Boolean(process.env['CI']),
  reporter: [['list']],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    channel: process.env['PLAYWRIGHT_CHANNEL'] ?? '',
  },
  webServer: {
    command: `pnpm exec vite preview --outDir storybook-static --host 127.0.0.1 --port ${PORT}`,
    port: PORT,
  },
});
