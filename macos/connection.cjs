// Keep the server and its credential together. The renderer supplies only an API path.
function readerOrigin(input) {
  const value = input.trim()
  if (!/^https:\/\/[^/?#\\@\s]+\/?$/i.test(value)) throw new Error("address")
  const url = new URL(value)
  if (!url.hostname || url.username || url.password) {
    throw new Error("address")
  }
  return url.origin
}

async function requestReader(account, path, options, send) {
  const origin = readerOrigin(account.origin)
  const url = new URL(path, origin)
  if (
    !path.startsWith("/api/v1/") ||
    url.origin !== origin ||
    !url.pathname.startsWith("/api/v1/") ||
    url.username ||
    url.password ||
    url.hash
  )
    throw new Error("path")
  const headers = { authorization: "Bearer " + account.token }
  if (options.contentType) headers["content-type"] = options.contentType
  return send(url.href, {
    method: options.method ?? "GET",
    headers,
    body: options.body,
    credentials: "omit",
    redirect: "error",
    cache: "no-store",
    signal: options.signal ?? AbortSignal.timeout(600_000),
  })
}

async function authenticate(account, send) {
  try {
    const response = await requestReader(
      account,
      "/api/v1/me",
      { signal: AbortSignal.timeout(12_000) },
      send,
    )
    return await sessionState(response)
  } catch {
    return "offline"
  }
}

async function sessionState(response) {
  if ([401, 403].includes(response.status)) return "denied"
  if (response.status >= 500 || response.status === 429) return "offline"
  if (!response.ok) return "incompatible"
  const me = await response.json().catch(() => null)
  return me?.handle === "reader" && me?.id && me.settings ? "ok" : "incompatible"
}

const fs = require("node:fs/promises")

function createVault(file, storage) {
  async function available() {
    if (!(await storage.isAsyncEncryptionAvailable())) throw new Error("locked")
  }
  return {
    async read() {
      const data = await fs.readFile(file).catch((error) => {
        if (error.code === "ENOENT") return null
        throw error
      })
      if (!data) return null
      await available()
      const { result } = await storage.decryptStringAsync(data)
      const { origin, token, partition } = JSON.parse(result)
      if (!/^[a-f0-9-]{36}$/.test(partition)) throw new Error("profile")
      if (origin !== readerOrigin(origin) || typeof token !== "string" || !token)
        throw new Error("profile")
      return { origin, token, partition }
    },
    async save(account) {
      await available()
      const data = await storage.encryptStringAsync(JSON.stringify(account))
      const temporary = file + "." + crypto.randomUUID()
      await fs.writeFile(temporary, data, { flag: "wx", mode: 0o600 })
      await fs.rename(temporary, file).finally(() => fs.rm(temporary, { force: true }))
    },
    async forget() {
      await fs.rm(file, { force: true })
    },
  }
}

module.exports = { readerOrigin, requestReader, createVault, authenticate, sessionState }
