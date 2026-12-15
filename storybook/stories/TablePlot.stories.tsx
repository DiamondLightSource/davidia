import preview from '#.storybook/preview';
import ndarray from 'ndarray';
import { TableDisplay } from '@diamondlightsource/davidia';

const meta = preview.meta({
  title: 'Plots/Table',
  component: TableDisplay,
});

const numbers = Array.from({ length: 101 }, (_, i) => i);

export const Table = meta.story({
  args: {
    cellWidth: 100,
    cellValues: ndarray(new Float32Array(numbers.length * 5), [5, 20]),
    displayParams: {},
  },
  parameters: {
    layout: 'padded',
  },
});
