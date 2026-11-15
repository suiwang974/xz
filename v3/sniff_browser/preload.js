'use strict';
// 嗅探浏览器界面 ↔ 主进程桥（只暴露这几个调用，不给页面 Node 能力）
const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('sb', {
  navigate: (u) => ipcRenderer.invoke('sb:navigate', u),
  go: (what) => ipcRenderer.invoke('sb:go', what),
  layout: (l) => ipcRenderer.invoke('sb:layout', l),
  state: () => ipcRenderer.invoke('sb:state'),
  push: (keys) => ipcRenderer.invoke('sb:push', keys),
  pushAll: (onlyNew) => ipcRenderer.invoke('sb:pushAll', onlyNew),
  clear: () => ipcRenderer.invoke('sb:clear'),
  copy: (t) => ipcRenderer.invoke('sb:copy', t),
  setTheme: (t) => ipcRenderer.invoke('sb:theme', t),
  ping: () => ipcRenderer.invoke('sb:ping'),
  on: (ch, fn) => { if (['update', 'nav', 'toast', 'theme'].includes(ch)) ipcRenderer.on('sb:' + ch, (e, d) => fn(d)); },
});
