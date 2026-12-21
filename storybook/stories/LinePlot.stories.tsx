import preview from '#.storybook/preview';
import ndarray from 'ndarray';
import { GlyphType, LinePlot } from '@diamondlightsource/davidia';

const meta = preview.meta({
  title: 'Plots/Line',
  component: LinePlot,
});

export const Single = meta.story({
  args: {
    plotConfig: {
      title: 'Sample Line Plot',
      xLabel: 'x-axis',
      yLabel: 'y-axis',
    },
    lineData: [
      {
        key: 'squares',
        lineParams: {
          colour: 'purple',
          width: 1,
          pointSize: 4,
          lineOn: true,
          glyphType: GlyphType.Circle,
          name: 'Single line',
        },
        x: ndarray(new Float32Array([1, 2, 3, 4, 6, 10])),
        xDomain: [1, 10],
        y: ndarray(new Float32Array([1, 4, 9, 16, 36, 100])),
        yDomain: [1, 100],
        defaultIndices: false,
      },
    ],
    xDomain: [0, 11],
    yDomain: [0, 101],
  },
});

export const Multi = meta.story({
  args: {
    plotConfig: {
      title: 'Sample Multiline Plot',
      xLabel: 'x-axis',
      yLabel: 'y-axis',
    },
    lineData: [
      {
        key: 'tuvwxyz',
        lineParams: {
          name: 'first',
          colour: 'red',
          pointSize: 8,
          lineOn: true,
        },
        x: ndarray(new Float32Array([10, 12, 13, 16, 19, 20])),
        xDomain: [10, 20],
        y: ndarray(new Float32Array([1, 2, 3, 6, 9, 11])),
        yDomain: [1, 11],
        defaultIndices: false,
      },
      {
        key: 'qrs',
        lineParams: {
          name: 'second',
          colour: 'green',
          pointSize: 12,
          width: 2,
          lineOn: true,
        },
        x: ndarray(new Float32Array([10, 12, 13, 16, 19, 20, 22, 25])),
        xDomain: [10, 25],
        y: ndarray(new Float32Array([4, 3, 2, 4, 7, 11, 16, 11])),
        yDomain: [1, 11],
        defaultIndices: false,
      },
    ],
    xDomain: [8, 27],
    yDomain: [0, 17],
  },
});

export const DisableSelections = meta.story({
  args: {
    ...Single.input.args,
    canEditSelections: false,
  },
});

export const SingleSelectionOption = meta.story({
  args: {
    ...Single.input.args,
    selectionOptions: { verticalAxis: 2 },
  },
});

export const MultipleSelectionOption = meta.story({
  args: {
    ...Single.input.args,
    selectionOptions: { verticalAxis: 2, line: 0 },
  },
});

export const NoToolbar = meta.story({
  args: {
    ...Single.input.args,
    customToolbarChildren: null,
  },
});

export const CustomToolbar = meta.story({
  args: {
    ...Single.input.args,
    customToolbarChildren: <button>custom</button>,
  },
});
