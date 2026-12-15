import { definePreview } from '@storybook/react-vite';
import addonDocs from '@storybook/addon-docs';

export default definePreview({
  parameters: {
    controls: {
      matchers: {
        color: /(background|color)$/i,
        date: /Date$/i,
      },
    },
  },
  tags: ['autodocs'],
  addons: [addonDocs()],
});
