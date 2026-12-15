import preview from '#.storybook/preview';
import ndarray from 'ndarray';
import { INTERPOLATORS } from '@h5web/lib';
import { Domain, HeatmapPlot, ScaleType } from '@diamondlightsource/davidia';

const meta = preview.meta({
  title: 'Plots/Heatmap',
  component: HeatmapPlot,
});

export const Heatmap = meta.story({
  args: {
    plotConfig: {
      title: 'Sample Heatmap Plot',
      xLabel: 'x-axis',
      yLabel: 'y-axis',
    },
    values: ndarray(new Float32Array([5, 10, 15, 1.5, 4.5, 3.5]), [3, 2]),
    aspect: 'auto',
    domain: [0, 20] as Domain,
    heatmapScale: ScaleType.Linear,
    colourMap: 'Sinebow',
  },
  argTypes: {
    colourMap: {
      control: { type: 'select' },
      options: Object.keys(INTERPOLATORS),
    },
  },
});
