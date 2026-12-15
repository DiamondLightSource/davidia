import preview from '#.storybook/preview';
import { VideoPlot } from '@diamondlightsource/davidia';

const meta = preview.meta({
  title: 'Plots/Video',
  component: VideoPlot,
});

export const Video = meta.story({
  args: {
    plotConfig: {
      title: 'Sample Video Plot',
      xLabel: 'x-axis',
      yLabel: 'y-axis',
    },
    // sourceURL: "http://localhost:8080/stream.mjpeg",
    // isImage: true,
    sourceURL: 'Jellyfish_1080_10s_2MB.webm',
  },
});
