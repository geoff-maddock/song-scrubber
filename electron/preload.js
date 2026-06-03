'use strict';
// Minimal, safe bridge. Phase 4 extends `ss` with native saveExport/openSong;
// for now it just lets the renderer feature-detect that it's running in the
// desktop shell (the web app sees no `window.ss` and keeps its browser flow).
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('ss', {
  desktop: true,
  platform: process.platform,
  // Native Save dialog. bytes: ArrayBuffer. Returns {canceled, path}.
  saveExport: (filename, bytes) =>
    ipcRenderer.invoke('ss:saveExport', { filename, bytes: new Uint8Array(bytes) }),
});
