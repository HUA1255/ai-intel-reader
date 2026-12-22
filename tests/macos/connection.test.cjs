const test = require("node:test")
const assert = require("node:assert/strict")
const { readerOrigin, requestReader } = require("../../macos/connection.cjs")

test("accept a private HTTPS origin, never send credentials to another origin or a redirect", async () => {
  assert.equal(
    readerOrigin(" https://READER.example.invalid:443/ "),
    "https://reader.example.invalid",
  )
  for (const address of [
    "http://reader.invalid",
    "https://user@reader.invalid",
    "https://reader.invalid/path",
    "https://reader.invalid?value=1",
    "https://reader.invalid#part",
    "file:///tmp",
    "https://a\\@b",
    "",
  ]) {
    assert.throws(() => readerOrigin(address), address)
  }
  const account = { origin: "https://reader.invalid", token: "fixture" }
  const calls = []
  const send = async (url, options) => {
    calls.push(url)
    assert.equal(options.headers.authorization, "Bearer fixture")
    assert.equal(options.redirect, "error")
    assert.equal(options.credentials, "omit")
    return Response.json({ id: "1" })
  }
  for (const path of [
    "//wrong.invalid/api/v1/me",
    "/api/v1/../outside",
    "/other",
    "https://wrong.invalid/api/v1/me",
  ]) {
    await assert.rejects(requestReader(account, path, {}, send))
  }
  await requestReader(account, "/api/v1/items?q=test", { method: "GET" }, send)
  assert.deepEqual(calls, ["https://reader.invalid/api/v1/items?q=test"])
})

const fs = require("node:fs/promises")
const os = require("node:os")
const { join } = require("node:path")
const { createVault, authenticate } = require("../../macos/connection.cjs")

test("restart restores only an authenticated account, offline failures retain it, forget removes it", async (t) => {
  const folder = await fs.mkdtemp(join(os.tmpdir(), "reader-fixture-"))
  t.after(() => fs.rm(folder, { recursive: true, force: true }))
  const file = join(folder, "profile")
  const store = new Map()
  const keys = {
    async isAsyncEncryptionAvailable() {
      return true
    },
    async encryptStringAsync(value) {
      store.set("opaque", value)
      return Buffer.from("opaque")
    },
    async decryptStringAsync(value) {
      return { result: store.get(value.toString()) }
    },
  }
  const vault = createVault(file, keys)
  const account = {
    origin: "https://example.invalid",
    token: "fixture",
    partition: crypto.randomUUID(),
  }
  assert.equal(await vault.read(), null)
  const authorized = async () => Response.json({ id: "1", handle: "reader", settings: {} })
  const denied = async () => new Response("", { status: 401 })
  assert.equal(await authenticate(account, denied), "denied")
  assert.equal(await authenticate(account, async () => new Response("<html>")), "incompatible")
  assert.equal(await authenticate(account, authorized), "ok")
  await vault.save(account)
  assert.equal(await fs.readFile(file, "utf8"), "opaque")
  const restored = createVault(file, keys)
  assert.deepEqual(await restored.read(), account)
  assert.equal(
    await authenticate(account, async () => {
      throw new Error("offline")
    }),
    "offline",
  )
  assert.deepEqual(await restored.read(), account)
  await restored.forget()
  assert.equal(await vault.read(), null)
  keys.isAsyncEncryptionAvailable = async () => false
  await assert.rejects(vault.save(account))
  assert.deepEqual(await fs.readdir(folder), [])
})
