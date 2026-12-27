import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

const PAGES = [
  { path: '/', heading: /\d{4}$/ },
  { path: '/forecast?zone=peninsula', heading: 'Peninsula' },
  { path: '/backtest?zone=peninsula', heading: /^Backtest/ },
  { path: '/leaderboard?zone=peninsula', heading: 'Leaderboard' },
  { path: '/what-if?zone=peninsula', heading: /^What if/ },
  { path: '/data?zone=peninsula', heading: /^Data checks/ },
];

test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => {
    throw error;
  });
  page.on('console', (message) => {
    if (message.type() === 'error') throw new Error(message.text());
  });
});

for (const { path, heading } of PAGES) {
  test(`${path} loads, is accessible and never scrolls sideways`, async ({ page }) => {
    await page.goto(path);
    await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible();
    await expect(page.getByRole('status', { name: 'Loading' })).toHaveCount(0);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html ?? ''}`)).toEqual([]);
  });
}

test('choosing a system and a day keeps both in the address', async ({ page }) => {
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Electricity systems' })
    .getByRole('link', { name: /^Peninsula/ })
    .click();
  await expect(page).toHaveURL(/\/forecast\?.*zone=peninsula/);
  await page.getByRole('button', { name: 'Previous day' }).click();
  await expect(page).toHaveURL(/day=\d{4}-\d{2}-\d{2}/);
});

test('the actual demand can be hidden and shown', async ({ page }) => {
  await page.goto('/forecast?zone=peninsula');
  await page.getByRole('button', { name: 'Previous day' }).click();
  await page.getByRole('button', { name: 'Previous day' }).click();
  const toggle = page.getByRole('button', { name: 'Actual demand' });
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-pressed', 'false');
});

test('a warmer day changes the scenario, and reset brings it back', async ({ page }) => {
  await page.goto('/what-if?zone=peninsula');
  const slider = page.getByRole('slider');
  await slider.focus();
  const answer = page.waitForResponse('**/api/scenario');
  await page.keyboard.press('End');
  expect((await answer).ok()).toBe(true);
  await expect(page).toHaveURL(/warmer=8/);
  await expect(page.locator('.figure-value').first()).not.toHaveText(/^0/);
  await page.getByRole('button', { name: 'Reset' }).click();
  await expect(page).not.toHaveURL(/warmer/);
});

test('the leaderboard sorts by any column', async ({ page }) => {
  await page.goto('/leaderboard?zone=peninsula');
  await page.getByRole('button', { name: 'MAPE' }).click();
  await expect(page.getByRole('columnheader', { name: 'MAPE' })).toHaveAttribute(
    'aria-sort',
    'ascending',
  );
});

test('the palette opens with the keyboard', async ({ page }, info) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await page.keyboard.press('Control+k');
  await page.getByPlaceholder('Search systems and pages').fill('balearic');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/zone=balearic/);
  expect(info.errors).toHaveLength(0);
});
