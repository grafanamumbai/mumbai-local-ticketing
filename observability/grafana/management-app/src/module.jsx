import React, { useMemo } from 'react';
import { AppPlugin } from '@grafana/data';
import { PluginPage } from '@grafana/runtime';
import { buildScene } from './scene';

function ManagementApp() {
  const scene = useMemo(buildScene, []);
  return (
    <PluginPage>
      <scene.Component model={scene} />
    </PluginPage>
  );
}

export const plugin = new AppPlugin().setRootPage(ManagementApp);
