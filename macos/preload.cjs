const { contextBridge, ipcRenderer } = require("electron")

contextBridge.exposeInMainWorld("reader", {
  setup: (action, input) => ipcRenderer.invoke("reader:setup", action, input),
})
