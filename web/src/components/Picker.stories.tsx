import type { Meta, StoryObj } from '@storybook/react-vite';
import { useState } from 'react';

import { Picker } from './Picker';

const OPTIONS = [
  { value: 'ensemble', label: 'GridCast ensemble' },
  { value: 'lightgbm', label: 'LightGBM' },
  { value: 'naive', label: 'Same hour last week' },
];

const meta: Meta<typeof Picker> = { title: 'Controls/Picker', component: Picker };
export default meta;

export const Model: StoryObj<typeof Picker> = {
  render: () => {
    const Example = () => {
      const [value, setValue] = useState('ensemble');
      return <Picker label="Model" value={value} options={OPTIONS} onChange={setValue} />;
    };
    return <Example />;
  },
};
