import type { Meta, StoryObj } from '@storybook/react-vite';
import { RotateCcw } from 'lucide-react';

const meta: Meta = { title: 'Controls/Button' };
export default meta;

export const Default: StoryObj = {
  render: () => (
    <button type="button" className="button">
      <RotateCcw size={16} aria-hidden="true" />
      Reset
    </button>
  ),
};
export const Quiet: StoryObj = {
  render: () => (
    <button type="button" className="button button-quiet">
      Go to <kbd>Ctrl K</kbd>
    </button>
  ),
};
export const Disabled: StoryObj = {
  render: () => (
    <button type="button" className="button" disabled>
      Reset
    </button>
  ),
};
