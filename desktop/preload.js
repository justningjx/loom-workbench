const { contextBridge } = require("electron");
contextBridge.exposeInMainWorld("loomDesktop", {
  platform: process.platform,
  desktop: true,
});
