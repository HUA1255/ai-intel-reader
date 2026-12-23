// Only the main process owns the local credentials, pipe and ephemeral API port.
const { spawn } = require("node:child_process")
const { randomBytes } = require("node:crypto")
const fs = require("node:fs/promises")
const { join } = require("node:path")
const { once } = require("node:events")
const { createInterface } = require("node:readline")
const { authenticate } = require("./connection.cjs")

const secret = () => randomBytes(32).toString("hex")
async function credentials(home, storage) {
  const file = join(home, "local.bin")
  if (!(await storage.isAsyncEncryptionAvailable())) throw Error("storage")
  try {
    const { result } = await storage.decryptStringAsync(await fs.readFile(file))
    return JSON.parse(result)
  } catch (error) {
    if (error.code !== "ENOENT") throw error
    const entries = await fs.readdir(home)
    if (entries.length) throw Error("missing local profile")
    const keys = {
      admin: secret(),
      database: secret(),
      engine: secret(),
      settings: secret(),
    }
    const data = await storage.encryptStringAsync(JSON.stringify(keys))
    await fs.writeFile(file, data, { flag: "wx", mode: 0o600 })
    return keys
  }
}

function localReader(profile, storage, onFailure) {
  const home = join(profile, "LocalReader")
  const mode = join(profile, "prefer-local")
  let active

  async function stop() {
    const previous = active
    if (!previous) return
    active = undefined
    previous.child.stdin.end()
    await previous.closed
  }

  async function start() {
    if (active?.account) return active.account
    await fs.mkdir(home, { recursive: true, mode: 0o700 })
    const keys = await credentials(home, storage)
    const token = secret()
    const binary = process.platform === "win32" ? "reader-api.exe" : "reader-api"
    const env = {}
    for (const key of [
      "SystemRoot",
      "ComSpec",
      "PATH",
      "TEMP",
      "TMP",
      "HOME",
      "TMPDIR",
      "USERPROFILE",
      "APPDATA",
      "LOCALAPPDATA",
    ]) {
      if (process.env[key]) env[key] = process.env[key]
    }
    const child = spawn(join(process.resourcesPath, "service", "reader-api", binary), [], {
      cwd: home,
      env,
      windowsHide: true,
      stdio: ["pipe", "pipe", "ignore"],
    })
    child.stdin.on("error", () => {})
    const closed = new Promise((resolve) => child.once("close", resolve))
    const instance = { child, closed }
    active = instance
    void closed.then(() => {
      if (active !== instance) return
      active = undefined
      if (instance.account) onFailure()
    })
    const lines = createInterface({ input: child.stdout })
    const abort = AbortSignal.timeout(110000)
    try {
      const ready = Promise.race([
        once(lines, "line", { signal: abort }),
        once(child, "error", { signal: abort }).then(() => {
          throw Error("start")
        }),
        closed.then(() => {
          throw Error("closed")
        }),
      ])
      child.stdin.write(JSON.stringify({ ...keys, token }) + "\n")
      const [port] = await ready
      if (!/^[1-9]\d{0,4}$/.test(port) || Number(port) > 65535) throw Error("port")
      const origin = "https://local-reader.invalid"
      const send = (address, options) => {
        if (active !== instance || new URL(address).origin !== origin) throw Error("inactive")
        return fetch("http://127.0.0.1:" + port + address.slice(origin.length), options)
      }
      const account = { origin, token, partition: "local", send }
      if ((await authenticate(account, send)) !== "ok" || active !== instance) throw Error("login")
      instance.account = account
      return account
    } catch (error) {
      await stop()
      throw error
    } finally {
      lines.close()
    }
  }

  return {
    start,
    stop,
    running: () => Boolean(active),
    preferred: () =>
      fs.stat(mode).then(
        () => true,
        () => false,
      ),
    prefer: (value) => (value ? fs.writeFile(mode, "local") : fs.rm(mode, { force: true })),
  }
}

module.exports = { localReader }
