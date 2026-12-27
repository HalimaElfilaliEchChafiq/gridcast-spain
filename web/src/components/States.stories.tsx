import type { Meta, StoryObj } from '@storybook/react-vite';

import { ApiError } from '../lib/api';
import { ErrorNote, Skeleton } from './States';

const meta: Meta<typeof ErrorNote> = {
  title: 'States/Error note',
  component: ErrorNote,
  args: { onRetry: () => undefined },
};
export default meta;
type Story = StoryObj<typeof ErrorNote>;

export const Offline: Story = {
  args: { error: new ApiError('The forecasting service cannot be reached.', 0) },
};
export const NoForecast: Story = {
  args: { error: new ApiError("No forecast for zone 'melilla' on 2026-12-30", 404) },
};
export const Loading: StoryObj = {
  render: () => <Skeleton className="skeleton-chart" />,
};
