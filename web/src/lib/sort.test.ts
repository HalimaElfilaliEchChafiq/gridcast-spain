import { expect, it } from 'vitest';

import { sortRows } from './sort';

const rows = [
  { name: 'b', score: 2 },
  { name: 'a', score: null },
  { name: 'c', score: 1 },
];

it('keeps empty cells last in both directions', () => {
  const names = (descending: boolean) =>
    sortRows(rows, { key: 'score', descending }).map((r) => r.name);
  expect(names(false)).toEqual(['c', 'b', 'a']);
  expect(names(true)).toEqual(['b', 'c', 'a']);
});

it('sorts text and leaves the input alone', () => {
  expect(sortRows(rows, { key: 'name', descending: false }).map((r) => r.name)).toEqual([
    'a',
    'b',
    'c',
  ]);
  expect(rows[0]?.name).toBe('b');
});
