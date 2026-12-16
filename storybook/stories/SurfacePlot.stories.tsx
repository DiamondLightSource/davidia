import preview from '#.storybook/preview';
import ndarray from 'ndarray';
import { INTERPOLATORS } from '@h5web/lib';
import { ScaleType, SurfacePlot } from '@diamondlightsource/davidia';

const meta = preview.meta({
  title: 'Plots/Surface',
  component: SurfacePlot,
});

const xx = ndarray(
  new Float32Array([-3, -2, -1, 0, 1, 2, 3, 4, 5, 6, 7, 8]),
  [3, 4]
);
const yy = ndarray(new Float32Array([-2, -0.5, 0, 1, 2.5, 1, 0, -1]), [2, 4]);
const values = ndarray(new Float32Array(xx.shape[0] * yy.shape[1]), [
  xx.shape[0],
  yy.shape[1],
]);

for (let i = 0; i < xx.shape[0]; i++) {
  for (let j = 0; j < yy.shape[1]; j++) {
    values.set(i, j, Math.sin(xx.get(i, j)) + yy.get(0, j));
  }
}

export const Surface = meta.story({
  args: {
    plotConfig: {
      title: 'Surface Plot',
      xLabel: 'x-axis',
      yLabel: 'y-axis',
      xScale: ScaleType.Linear,
      yScale: ScaleType.Linear,
    },
    heightValues: values,
    domain: [-2, 2],
    surfaceScale: ScaleType.Linear,
    colourMap: 'Turbo',
  },
  argTypes: {
    colourMap: {
      control: { type: 'select' },
      options: Object.keys(INTERPOLATORS),
    },
  },
});
