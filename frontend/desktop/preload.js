/*
Input: Desktop IPC requests from the page
Output: Safe project, whiteboard, and auth methods in the page
Processing: Exposes limited Electron actions through the context bridge
Changed by: Claude Opus 5.6
Date: 2026-12-25
*/

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('plovaneDesktop', {
  selectProject: () => ipcRenderer.invoke('select-project'),
  connectProject: project => ipcRenderer.invoke('connect-project', project),
  openWhiteboard: url => ipcRenderer.invoke('open-whiteboard', url),
  goHome: () => ipcRenderer.invoke('go-home'),
});

contextBridge.exposeInMainWorld('plovaneAuth', {
  request: call => ipcRenderer.invoke('auth-request', call),
  saveSession: session => ipcRenderer.invoke('save-session', session),
  loadSession: () => ipcRenderer.invoke('load-session'),
  clearSession: () => ipcRenderer.invoke('clear-session'),
});
