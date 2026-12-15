import { defineMain } from '@storybook/react-vite/node';
export default defineMain({
  stories: [
    '../stories/**/*.mdx',
    '../stories/**/*.stories.@(js|jsx|mjs|ts|tsx)',
  ],

  staticDirs: [
    {
      from: '../../typedocs',
      to: 'typedocs',
    },
    '../public',
  ],

  addons: ['@storybook/addon-docs'],

  framework: {
    name: '@storybook/react-vite',
    options: {},
  },

  docs: {},

  core: {
    builder: '@storybook/builder-vite',
    disableTelemetry: true,
  },

  storySorts: [
    {
      order: [
        'Plots',
        [
          'Line',
          'Image',
          'Heatmap',
          'Scatter',
          'Surface',
          'Table',
          'Video',
          'ConnectedPlot',
        ],
        'Modals',
        'Toolbar Components',
      ],
    },
  ],
});
