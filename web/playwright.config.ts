import { defineConfig, devices } from '@playwright/test';

const baseURL = process.env['GRIDCAST_URL'] ?? 'http://127.0.0.1:8410';

export default defineConfig({
  testDir: 'e2e',
  timeout: 30_000,
  fullyParallel: true,
  forbidOnly: Boolean(process.env['CI']),
  retries: process.env['CI'] ? 1 : 0,
  workers: 3,
  reporter: [['list']],
  use: { baseURL, trace: 'retain-on-failure', channel: process.env['PLAYWRIGHT_CHANNEL'] ?? '' },
  projects: [
    {
      name: 'desktop',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1920, height: 1080 } },
    },
    { name: 'phone', use: { ...devices['Desktop Chrome'], viewport: { width: 390, height: 844 } } },
  ],
});
