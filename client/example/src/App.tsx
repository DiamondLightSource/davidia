import { Tab, TabList, TabPanel, Tabs } from 'react-tabs';

import 'react-tabs/style/react-tabs.css';
import './App.css';

import { ConnectedTab } from './ConnectedTab';
import { LineTab } from './LineTab';
import { ImageTab } from './ImageTab';
import { AnyTab } from './AnyTab';
import { ARPESTab } from './ARPESTab';

export default function App() {
  const uuid = crypto.randomUUID().slice(-8);
  const host = import.meta.env.VITE_WS_HOST ?? window.location.hostname;
  const port = import.meta.env.VITE_WS_PORT ?? window.location.port;
  console.log('App uuid:', uuid, 'host:', host, 'port:', port);
  return (
    <Tabs className={'outer-tabs'} forceRenderTabPanel>
      <TabList>
        <Tab>Connected</Tab>
        <Tab>ARPES Plot</Tab>
        <Tab>ARPES Explore</Tab>
        <Tab>Line</Tab>
        <Tab>Image</Tab>
        <Tab>Any</Tab>
      </TabList>
      <TabPanel>
        <ConnectedTab uuid={uuid} host={host} port={port} />
      </TabPanel>
      <TabPanel>
        <ARPESTab uuid={uuid} host={host} port={port} />
      </TabPanel>
      <TabPanel>
        {/* plots of this browser tab only: needs the server run with DVD_BATON_FREE_PREFIX=explore- */}
        <ARPESTab
          uuid={uuid}
          host={host}
          port={port}
          plotPrefix={`explore-${uuid}-`}
        />
      </TabPanel>
      <TabPanel>
        <LineTab />
      </TabPanel>
      <TabPanel>
        <ImageTab />
      </TabPanel>
      <TabPanel>
        <AnyTab />
      </TabPanel>
    </Tabs>
  );
}
