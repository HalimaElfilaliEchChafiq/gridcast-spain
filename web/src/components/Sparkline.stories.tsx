import type { Meta, StoryObj } from '@storybook/react-vite';

import { Sparkline } from './Sparkline';

const meta: Meta<typeof Sparkline> = { title: 'Data/Sparkline', component: Sparkline };
export default meta;
type Story = StoryObj<typeof Sparkline>;

export const WinterDay: Story = {
  args: {
    values: [
      26, 25, 24, 24, 24, 25, 28, 32, 34, 34, 33, 32, 32, 32, 31, 30, 31, 33, 36, 38, 38, 36, 32,
      29,
    ],
  },
};
export const Flat: Story = { args: { values: Array.from({ length: 24 }, () => 5) } };
