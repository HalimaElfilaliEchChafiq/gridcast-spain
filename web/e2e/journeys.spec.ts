import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

// The synthetic grid used in CI has no peninsula series.
const ZONE = process.env['GRIDCAST_ZONE'] ?? 'peninsula';
const ZONE_NAME = ZONE === 'national' ? 'Spain' : 'Peninsula';

const PAGES = [
  { path: '/', heading: /\d{4}$/ },
  { path: `/forecast?zone=${ZONE}`, heading: ZONE_NAME },
  { path: `/backtest?zone=${ZONE}`, heading: /^Backtest/ },
  { path: `/leaderboard?zone=${ZONE}`, heading: 'Leaderboard' },
  { path: `/what-if?zone=${ZONE}`, heading: /^What if/ },
  { path: `/data?zone=${ZONE}`, heading: /^Data checks/ },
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
    await expect(page.locator('main footer')).toContainText('Red Eléctrica de España');
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html ?? ''}`)).toEqual([]);
  });
}

test('nothing jumps while a page loads', async ({ page }) => {
  test.slow(); // Six pages, each held back on purpose.
  await page.addInitScript(() => {
    const seen = window as unknown as { shift: number };
    seen.shift = 0;
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries() as (PerformanceEntry & { value: number })[])
        seen.shift += entry.value;
    }).observe({ type: 'layout-shift', buffered: true });
  });
  // A slow answer keeps the placeholders on screen long enough to be compared with the content.
  await page.route('**/api/**', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 400));
    await route.continue();
  });
  for (const { path, heading } of PAGES) {
    await page.goto(path);
    await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible();
    await page.waitForLoadState('networkidle');
    await expect(page.locator('.skeleton')).toHaveCount(0);
    await page.waitForTimeout(300);
    const shift = await page.evaluate(() => (window as unknown as { shift: number }).shift);
    expect(shift, path).toBeLessThan(0.05);
  }
});

test('choosing a system and a day keeps both in the address', async ({ page }) => {
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Electricity systems' })
    .getByRole('link', { name: new RegExp(`^${ZONE_NAME}`) })
    .click();
  await expect(page).toHaveURL(new RegExp(`/forecast\\?.*zone=${ZONE}`));
  await page.getByRole('button', { name: 'Previous day' }).click();
  await expect(page).toHaveURL(/day=\d{4}-\d{2}-\d{2}/);
});

test('the actual demand can be hidden and shown', async ({ page }) => {
  await page.goto(`/forecast?zone=${ZONE}`);
  await page.getByRole('button', { name: 'Previous day' }).click();
  await page.getByRole('button', { name: 'Previous day' }).click();
  const toggle = page.getByRole('button', { name: 'Actual demand' });
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-pressed', 'false');
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-pressed', 'true');
});

test('a warmer day changes the scenario, and reset brings it back', async ({ page }) => {
  await page.goto(`/what-if?zone=${ZONE}`);
  const slider = page.getByRole('slider');
  await slider.focus();
  const answer = page.waitForResponse('**/api/scenario');
  await page.keyboard.press('End');
  expect((await answer).ok()).toBe(true);
  await expect(page).toHaveURL(/warmer=8/);
  await expect(page.locator('.figure-value').first()).not.toHaveText(/^0/);
  await page.getByRole('button', { name: 'Reset' }).click();
  await expect(page).not.toHaveURL(/warmer/);
  await expect(page.locator('.figure-value').first()).toHaveText(/^0/);
});

test('the backtest answers for every model it offers', async ({ page }) => {
  await page.goto(`/backtest?zone=${ZONE}`);
  const picker = page.getByRole('combobox', { name: 'Model' });
  await picker.click();
  const names = await page.getByRole('option').allTextContents();
  expect(names.length).toBeGreaterThan(2);
  await page.keyboard.press('Escape');
  const shown = await picker.textContent();
  for (const name of names.filter((other) => other !== shown)) {
    const answer = page.waitForResponse(/\/api\/backtest\/.*model=/);
    await picker.click();
    await page.getByRole('option', { name, exact: true }).click();
    expect((await answer).ok(), name).toBe(true);
    await expect(picker).toHaveText(name);
    await expect(page.locator('.loaded')).toHaveAttribute('aria-busy', 'false');
    await expect(page.getByRole('alert')).toHaveCount(0);
  }
});

test('the heat map stays still while the pointer moves over it', async ({ page }) => {
  await page.goto(`/backtest?zone=${ZONE}`);
  await expect(page.locator('.heat')).toBeVisible();
  const positions = await page.evaluate(async () => {
    const seen = new Set<number>();
    for (const cell of document.querySelectorAll('.heat-cell')) {
      cell.dispatchEvent(new MouseEvent('mouseover', { bubbles: true }));
      await new Promise(requestAnimationFrame);
      seen.add(Math.round(document.querySelector('.heat')?.getBoundingClientRect().top ?? 0));
    }
    return seen.size;
  });
  expect(positions).toBe(1);
});

test('a broken address falls back to the newest day', async ({ page }) => {
  await page.goto(`/forecast?zone=${ZONE}&day=2026-12-`);
  await expect(page.getByRole('heading', { level: 1, name: ZONE_NAME })).toBeVisible();
  await page.goto(`/backtest?zone=${ZONE}&period=x`);
  await expect(page.getByRole('heading', { level: 1, name: /^Backtest/ })).toBeVisible();
});

test('the leaderboard sorts by any column', async ({ page }) => {
  await page.goto(`/leaderboard?zone=${ZONE}`);
  await page.getByRole('button', { name: 'MAPE' }).click();
  await expect(page.getByRole('columnheader', { name: 'MAPE' })).toHaveAttribute(
    'aria-sort',
    'ascending',
  );
  await expect(page.locator('.scores tbody td:nth-child(3)').first()).toBeInViewport({ ratio: 1 });
  const cells = await page.locator('.scores tbody td:nth-child(3)').allTextContents();
  const values = cells.map((text) => Number.parseFloat(text));
  expect(values.length).toBeGreaterThan(2);
  expect(values).toEqual([...values].sort((a, b) => a - b));
});

test('a year can be typed into the date field', async ({ page }, info) => {
  test.skip(info.project.name === 'phone', 'a phone opens its own date picker');
  await page.goto(`/forecast?zone=${ZONE}`);
  const field = page.getByLabel('Forecast day');
  const day = await field.inputValue();
  await field.focus();
  await page.keyboard.press('Tab');
  await page.keyboard.press('Tab');
  await page.keyboard.type(day.slice(0, 4));
  await expect(field).toHaveValue(day);
  await expect(page).not.toHaveURL(/day=0/);
});

test('the palette opens with the keyboard', async ({ page }, info) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await page.keyboard.press('Control+k');
  await page.getByPlaceholder('Search systems and pages').fill('tenerife');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/zone=tenerife/);
  expect(info.errors).toHaveLength(0);
});
