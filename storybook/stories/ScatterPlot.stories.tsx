import preview from '#.storybook/preview';
import ndarray from 'ndarray';
import { INTERPOLATORS } from '@h5web/lib';
import { ScaleType, ScatterPlot } from '@diamondlightsource/davidia';

const meta = preview.meta({
  title: 'Plots/Scatter',
  component: ScatterPlot,
});

export const Scatter = meta.story({
  args: {
    domain: [0, 114],
    plotConfig: {
      title: 'Scatter Plot',
      xLabel: 'x-axis',
      yLabel: 'y-axis',
      xScale: ScaleType.Linear,
      yScale: ScaleType.Linear,
    },
    colourMap: 'Turbo',
    x: ndarray(new Int32Array([...Array(20).keys()]), [20]),
    y: ndarray(
      new Int32Array([...Array(10).keys(), ...Array(10).keys()]),
      [20]
    ),
    pointValues: ndarray(
      new Int32Array([...Array(20).keys()].map((x) => x * 6)),
      [20]
    ),
  },
  argTypes: {
    colourMap: {
      control: { type: 'select' },
      options: Object.keys(INTERPOLATORS),
    },
  },
});
