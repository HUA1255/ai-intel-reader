const { app, BrowserWindow, ipcMain, Menu, net, safeStorage, session, shell } = require("electron")
const { localReader } = require("./local.cjs")
const { join, resolve, sep } = require("node:path")
const { pathToFileURL } = require("node:url")
const {
  readerOrigin,
  requestReader,
  authenticate,
  createVault,
  sessionState,
} = require("./connection.cjs")

// Local files and the authenticated API share a private Chromium partition.
// No remote page receives the preload bridge or the reading credential.
const local = "https://reader.invalid"
const setupURL = pathToFileURL(join(__dirname, "connect.html")).href

function restrict(win) {
  const contents = win.webContents
  contents.session.setPermissionRequestHandler((_wc, permission, answer) => answer(false))
  contents.session.setPermissionCheckHandler(() => false)
  const external = (raw) => {
    try {
      const url = new URL(raw)
      if (url.href === local + "/folo-source.zip") {
        void shell.openExternal("https://github.com/HUA1255/ai-intel-reader")
        return
      }
      if (
        ["https:", "http:"].includes(url.protocol) &&
        url.origin !== local &&
        !url.username &&
        !url.password
      )
        void shell.openExternal(url.href).catch(() => {})
    } catch {}
  }
  contents.setWindowOpenHandler(({ url }) => {
    external(url)
    return { action: "deny" }
  })
  contents.on("will-navigate", (event, url) => {
    event.preventDefault()
    external(url)
  })
  contents.on("will-attach-webview", (event) => event.preventDefault())
}

function profileSession(account) {
  return session.fromPartition("persist:reader-" + account.partition, {
    cache: false,
  })
}

function readerSession(web, account, send, reconnect) {
  const ses = profileSession(account)
  ses.protocol.handle("http", () => new Response(null, { status: 403 }))
  ses.protocol.handle("https", async (request) => {
    const url = new URL(request.url)
    if (url.origin !== local) return new Response(null, { status: 403 })
    if (url.pathname.startsWith("/api/v1/")) {
      if (
        (!account.send && url.pathname.startsWith("/api/v1/ai/settings")) ||
        request.mode === "navigate" ||
        request.destination === "script"
      )
        return new Response(null, { status: 403 })
      try {
        const response = await requestReader(
          account,
          url.pathname + url.search,
          {
            method: request.method,
            contentType: request.headers.get("content-type"),
            body: request.body ? await request.arrayBuffer() : undefined,
            signal: AbortSignal.any([request.signal, AbortSignal.timeout(600_000)]),
          },
          send,
        )
        if (url.pathname === "/api/v1/me" && request.method === "GET") {
          const state = await sessionState(response.clone())
          if (state !== "ok") reconnect(state === "offline" ? "auto" : "expired")
        } else if (response.status === 401) reconnect("expired")
        const headers = new Headers({
          "cache-control": "no-store",
          "x-content-type-options": "nosniff",
          "content-security-policy": "default-src 'none'; sandbox",
        })
        for (const name of [
          "content-type",
          "retry-after",
          "content-disposition",
          "x-reader-error",
        ]) {
          if (response.headers.has(name)) headers.set(name, response.headers.get(name))
        }
        return new Response(response.body, {
          status: response.status,
          headers,
        })
      } catch {
        if (!request.signal.aborted) reconnect("auto")
        return new Response(null, { status: 503 })
      }
    }
    if (request.method !== "GET") return new Response(null, { status: 405 })
    // Only serve generated assets, never arbitrary paths on the host.
    const documentRequest =
      request.mode === "navigate" || request.headers.get("accept")?.includes("text/html")
    const file = url.pathname === "/" || documentRequest ? "/index.html" : url.pathname
    const path = resolve(web, "." + file)
    if (!path.startsWith(web + sep) || !/^\/[\w./@+-]+$/.test(file))
      return new Response(null, { status: 404 })
    return net.fetch(pathToFileURL(path).href).catch(() => new Response(null, { status: 404 }))
  })
  return ses
}

async function launch({ web, send = (url, init) => net.fetch(url, init) }) {
  await app.whenReady()
  const vault = createVault(join(app.getPath("userData"), "connection.bin"), safeStorage)
  let win,
    connecting = false,
    generation = 0
  const embedded = localReader(app.getPath("userData"), safeStorage, () => {
    if (win && !win.isDestroyed()) settings("failed")
  })
  app.on("before-quit", (event) => {
    if (embedded.running()) {
      event.preventDefault()
      void embedded.stop().finally(() => app.quit())
    }
  })
  function replace(next) {
    const previous = win
    win = next
    generation++
    restrict(next)
    if (previous && !previous.isDestroyed()) previous.destroy()
    next.on("closed", () => {
      if (win === next) {
        win = undefined
        generation++
      }
    })
  }
  function settings(state = "setup") {
    if (connecting) return
    const next = new BrowserWindow({
      width: 510,
      height: 684,
      resizable: false,
      title: "AI Intel Reader",
      webPreferences: {
        preload: join(__dirname, "preload.cjs"),
        sandbox: true,
        contextIsolation: true,
        nodeIntegration: false,
      },
    })
    replace(next)
    void next.loadURL(setupURL + "#" + state)
  }
  function read(account) {
    const ses = readerSession(web, account, account.send ?? send, (state) => {
      if (win === next) settings(state)
    })
    const next = new BrowserWindow({
      width: 1380,
      height: 890,
      minWidth: 520,
      minHeight: 420,
      title: "AI Intel Reader",
      webPreferences: {
        session: ses,
        sandbox: true,
        contextIsolation: true,
        nodeIntegration: false,
      },
    })
    replace(next)
    next.on("closed", () => {
      ses.protocol.unhandle("https")
      ses.protocol.unhandle("http")
      ses.flushStorageData()
    })
    void next.loadURL(local + "/")
  }

  ipcMain.handle("reader:setup", async (event, action, input) => {
    if (
      event.sender !== win?.webContents ||
      event.senderFrame !== event.sender.mainFrame ||
      event.senderFrame.url.split("#")[0] !== setupURL ||
      connecting
    )
      return { state: "busy" }
    const current = generation
    connecting = true
    try {
      if (action === "local" || (action === "auto" && (await embedded.preferred()))) {
        try {
          const account = await embedded.start()
          if (current !== generation) {
            await embedded.stop()
            return { state: "busy" }
          }
          await embedded.prefer(true)
          read(account)
          return { state: "ok" }
        } catch {
          await embedded.stop()
          return { state: "failed" }
        }
      }
      if (action === "auto") action = "restore"
      if (action === "forget") {
        const saved = await vault.read().catch(() => null)
        if (saved) await profileSession(saved).clearStorageData()
        await vault.forget()
        return { state: "forgotten" }
      }
      let account
      if (action === "connect") {
        try {
          const origin = readerOrigin(input.origin)
          const token = input.token.trim()
          if (!/^[!-~]+$/.test(token)) return { state: "denied" }
          account = { origin, token }
        } catch {
          return { state: "address" }
        }
      } else if (action === "restore" || action === "describe") {
        account = await vault.read()
        if (!account) return { state: "setup" }
        if (action === "describe") return { state: "setup", origin: account.origin }
      } else return { state: "error" }
      const state = await authenticate(account, send)
      if (current !== generation) return { state: "busy" }
      if (state !== "ok") return { state, origin: account.origin }
      if (action === "connect") {
        const saved = await vault.read().catch(() => null)
        const same = saved?.origin === account.origin && saved.token === account.token
        account.partition = same ? saved.partition : crypto.randomUUID()
        await vault.save(account)
        if (saved && !same) await profileSession(saved).clearStorageData()
      }
      await embedded.prefer(false)
      await embedded.stop()
      if (current === generation) read(account)
      return { state: "ok" }
    } catch {
      return { state: "locked" }
    } finally {
      connecting = false
    }
  })

  Menu.setApplicationMenu(
    Menu.buildFromTemplate([
      {
        label: "AI Intel Reader",
        submenu: [
          {
            id: "connection",
            label: "服务器与登录…",
            accelerator: "CmdOrCtrl+,",
            click: () => settings(),
          },
          { type: "separator" },
          { role: "quit" },
        ],
      },
      { role: "editMenu" },
      {
        role: "viewMenu",
        submenu: [
          { role: "reload" },
          { role: "resetZoom" },
          { role: "zoomIn" },
          { role: "zoomOut" },
          { role: "togglefullscreen" },
        ],
      },
      { role: "windowMenu" },
    ]),
  )
  app.on("activate", () => {
    if (!win) settings("auto")
  })
  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") app.quit()
  })
  settings("auto")
}

module.exports = { launch }
