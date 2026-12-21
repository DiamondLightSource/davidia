import preview from '#.storybook/preview';
import {
  AxialSelection,
  BatonContextProvider,
  ConnectedPlot,
} from '@diamondlightsource/davidia';

const meta = preview.meta({
  title: 'Plots/ConnectedPlot',
  component: ConnectedPlot,
});

/**
 * If the plot server connection is not available, see the `Using Davidia` tab for how to set it up.
 */
export const Plot = meta.story({
  args: {
    plotId: 'plot_0',
    hostname: '127.0.0.1',
    port: '8000',
    uuid: 'fg5678jk',
  },
  render: (_args) => (
    <BatonContextProvider>
      <ConnectedPlot {..._args} />
    </BatonContextProvider>
  ),
});

const rect = new AxialSelection([1, 1], 20, 1);
rect.permanent = true;

export const InitialSelections = meta.story({
  args: {
    plotId: 'plot_0',
    hostname: '127.0.0.1',
    port: '8000',
    uuid: 'xy1234kl',
    selections: [rect],
  },
});
