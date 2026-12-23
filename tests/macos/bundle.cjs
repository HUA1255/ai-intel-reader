// Launch the actual bundle with a new profile. Use only the bundled service.
const { createRequire } = require("node:module")
const { join, resolve } = require("node:path")
const { mkdtemp, rm } = require("node:fs/promises")
const { tmpdir } = require("node:os")
const { _electron } = createRequire(resolve(__dirname, "../../client/package.json"))("playwright")

async function verify() {
  const profile = await mkdtemp(join(tmpdir(), "reader-bundle-"))
  let packaged
  try {
    const launch = () => _electron.launch({
      executablePath:
        process.env.READER_TEST_BINARY ||
        resolve(__dirname, "../../dist/AI Intel Reader.app/Contents/MacOS/AI Intel Reader"),
      args: ["--user-data-dir=" + profile],
      timeout: 30000,
    })
    packaged = await launch()
    const window = await packaged.firstWindow({ timeout: 12000 })
    window.setDefaultTimeout(12000)
    await window.locator("#origin").fill("http://demo.invalid")
    await window.locator("#token").fill("sample")
    await window.locator("#connect").click()
    await window.getByText(/请填写 HTTPS 根地址/).waitFor()
    const next = packaged.waitForEvent("window", { timeout: 120000 })
    await window.getByRole("button", { name: "本地使用", exact: true }).click()
    const reader = await next
    await reader.waitForURL("https://reader.invalid/", { timeout: 30000 })
    await reader.waitForFunction(
      async () => {
        const result = await fetch("/api/v1/me")
        return result.ok && (await result.json()).handle === "reader"
      },
      null,
      { timeout: 20000 },
    )
    await reader.waitForFunction(async () => (await fetch("/api/v1/ai/settings")).ok)
    await packaged.close()
    packaged = await launch()
    const restored = await packaged.firstWindow({ timeout: 20000 })
    const reopened = restored.url().startsWith("https://reader.invalid")
      ? restored
      : await packaged.waitForEvent("window", { timeout: 120000 })
    await reopened.waitForURL("https://reader.invalid/", { timeout: 30000 })
    await reopened.waitForFunction(async () => (await fetch("/api/v1/sources")).ok)
    console.log("Packaged app opens, HTTPS validation, local login and restart PASS")
  } finally {
    await packaged?.close()
    await rm(profile, { recursive: true, force: true, maxRetries: 3 })
  }
}
verify().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
