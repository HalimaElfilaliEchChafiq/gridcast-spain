import type { Meta, StoryObj } from '@storybook/react-vite';

import { Figure } from './Figure';

const meta: Meta<typeof Figure> = {
  title: 'Data/Figure',
  component: Figure,
  decorators: [(Story) => <dl className="figures">{Story()}</dl>],
};
export default meta;
type Story = StoryObj<typeof Figure>;

export const WithUnit: Story = {
  args: {
    label: 'Forecast peak',
    value: '36,214',
    unit: 'MW',
    detail: '80% range 35,010 to 37,400',
  },
};
export const Pending: Story = {
  args: { label: 'Error on this day', value: 'Pending', detail: 'when the day is complete' },
};
export const LabelOnly: Story = { args: { label: 'Days replayed', value: 365 } };
