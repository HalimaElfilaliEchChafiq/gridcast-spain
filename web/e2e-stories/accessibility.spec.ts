import { readFileSync } from 'node:fs';

import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

interface StoryIndex {
  entries: Record<string, { id: string; title: string; name: string; type: string }>;
}

const file = new URL('../storybook-static/index.json', import.meta.url);
const index = JSON.parse(readFileSync(file, 'utf8')) as StoryIndex;

for (const story of Object.values(index.entries).filter((entry) => entry.type === 'story')) {
  test(`${story.title}, ${story.name}`, async ({ page }) => {
    // The add-on scans by itself, and two scans at once fail: this test runs the only one.
    await page.goto(`/iframe.html?id=${story.id}&viewMode=story&globals=a11y.manual:!true`);
    await expect(page.locator('#storybook-root > *').first()).toBeVisible();
    const { violations } = await new AxeBuilder({ page }).include('#storybook-root').analyze();
    expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html ?? ''}`)).toEqual([]);
  });
}
