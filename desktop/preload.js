const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("desktopLauncher", {
  onStatus: (callback) => {
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on("launcher:status", handler);
    return () => ipcRenderer.removeListener("launcher:status", handler);
  },
  retryStartup: () => ipcRenderer.invoke("launcher:retry"),
  openLogs: () => ipcRenderer.invoke("launcher:open-logs"),
});
