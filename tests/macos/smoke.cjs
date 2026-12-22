// Exercise the packaged renderer without any personal data or a real server.
const { createRequire } = require("node:module")
const { join, resolve } = require("node:path")
const { mkdtemp, rm, readFile } = require("node:fs/promises")
const { tmpdir } = require("node:os")
const assert = require("node:assert/strict")
const client = process.env.READER_TEST_CLIENT || resolve(__dirname, "../../client")
const deps = createRequire(join(client, "package.json"))
const { _electron } = deps("playwright")

async function smoke() {
  const profile = await mkdtemp(join(tmpdir(), "reader-smoke-"))
  let electron
  async function start(offline = false) {
    const env = {
      ...process.env,
      READER_TEST_PROFILE: profile,
      READER_TEST_CLIENT: client,
      OFFLINE_ONCE: offline ? "1" : "",
    }
    delete env.ELECTRON_RUN_AS_NODE
    electron = await _electron.launch({
      executablePath: deps("electron"),
      args: [join(__dirname, "fixture.cjs")],
      env,
      timeout: 15000,
    })
    return electron.firstWindow({ timeout: 10000 })
  }
  async function reader() {
    const page = await electron.waitForEvent("window", {
      timeout: 17000,
      predicate: async (p) => {
        await p.waitForURL("https://reader.invalid/**", { timeout: 12000 }).catch(() => {})
        return p.url().startsWith("https://reader.invalid/")
      },
    })
    await page.locator("[data-entry-id]").first().waitFor({ timeout: 30000 })
    assert.equal(await page.evaluate(() => sessionStorage.getItem("reader-session")), null)
    return page
  }
  try {
    const setup = await start()
    setup.setDefaultTimeout(12000)
    await setup.locator("#origin").fill("https://demo.invalid")
    await setup.locator("#token").fill("wrong")
    await setup.locator("#connect").click()
    await setup.getByText(/令牌无效/).waitFor()
    await setup.locator("#token").fill("sample-reader-only")
    const waiting = reader()
    await setup.locator("#connect").click()
    const page = await waiting
    await page.locator("[data-entry-id]").first().click()
    await page.getByTestId("entry-render").waitFor()
    const brief = page.getByTestId("reader-brief")
    if (!process.env.READER_TEST_PORT) {
      for (const message of [
        /公开正文|public text/i,
        /模型密钥|API key/i,
        /超时|timed out/i,
        /格式|format/i,
        /每日请求上限|daily request limit/i,
      ]) {
        await brief.getByText(message).waitFor({ timeout: 6500 })
        await brief.getByRole("button", { name: /重试|retry/i }).click()
      }
      await brief.getByText("重试成功").waitFor({ timeout: 6500 })
    } else {
      await brief.getByText("核心要点").waitFor({ timeout: 16000 })
    }
    await page.evaluate(() => localStorage.setItem("follow:reader-auto-brief", "false"))
    await electron.close()
    const saved = await readFile(join(profile, "connection.bin"))
    assert.ok(!saved.includes("sample-reader-only"))
    const retry = await start(true)
    const restored = reader()
    await retry.getByText(/自动重试/).waitFor({ timeout: 9000 })
    const reopened = await restored
    const checkReader = async (page) => {
      assert.equal(
        await page.evaluate(() => localStorage.getItem("follow:reader-auto-brief")),
        "false",
      )
      assert.equal(
        await page.evaluate(async () => (await fetch("/api/v1/ai/settings")).status),
        403,
      )
    }
    await checkReader(reopened)
    const nextWindow = () => electron.waitForEvent("window", { timeout: 15000 })
    const lost = nextWindow().then(() => reader())
    await electron.evaluate(({ app }) => app.emit("test-offline"))
    await reopened.evaluate(() => fetch("/api/v1/me").catch(() => {})).catch(() => {})
    const online = await lost
    await checkReader(online)
    const login = nextWindow()
    await electron.evaluate(({ app }) => app.emit("test-expired"))
    await online.evaluate(() => fetch("/api/v1/me").catch(() => {})).catch(() => {})
    const expired = await login
    await expired.getByText(/登录已失效/).waitFor({ timeout: 9000 })
    assert.equal(await expired.locator("#token").inputValue(), "")
    const menu = nextWindow()
    await electron.evaluate(({ Menu }) =>
      Menu.getApplicationMenu().getMenuItemById("connection").click(),
    )
    const settings = await menu
    await settings.locator("#forget:enabled").waitFor()
    await settings.locator("#forget").click()
    await settings.getByText(/已忘记/).waitFor({ timeout: 9000 })
    await assert.rejects(readFile(join(profile, "connection.bin")), { code: "ENOENT" })
    console.log("Electron login, reading, encrypted restart, retry and forget PASS")
  } finally {
    await electron?.close()
    await rm(profile, { recursive: true, force: true, maxRetries: 3 })
  }
}
smoke().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
