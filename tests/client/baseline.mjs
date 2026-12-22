import { createRequire } from "node:module"
import { join } from "node:path"
import { mkdtemp, rm, mkdir } from "node:fs/promises"
import { tmpdir } from "node:os"
import { fileURLToPath } from "node:url"
import assert from "node:assert/strict"
import { startFixture } from "./fixture.mjs"

const desktop = fileURLToPath(new URL("../../client/apps/desktop/", import.meta.url))
const require = createRequire(join(desktop, "package.json"))
const { chromium, _electron } = require("playwright")
const output = join(desktop, "out/baseline")
const viewport = { width: 1440, height: 900 }
const origin = "http://127.0.0.1:38537"
const args = [
  "--lang=zh-CN",
  "--force-device-scale-factor=1",
  "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
]

async function verify(page, target) {
  page.on("pageerror", (error) => console.error(error.message))
  page.on("console", (msg) => {
    if (msg.type() === "error") console.error(msg.text().slice(0, 260))
  })
  await page.emulateMedia({ colorScheme: "light" })
  await page.setViewportSize(viewport)
  try {
    if (target === "web") await page.goto(origin)
    const category = page.getByRole("button", { name: "AI 研究", exact: true })
    await category.waitFor({ timeout: 12000 })
    if ((await category.getAttribute("aria-expanded")) !== "true") await category.click()
    assert.equal(await category.getAttribute("aria-expanded"), "true")
    const first = page.getByText("推理服务的首字延迟", { exact: true }).first()
    await first.click({ timeout: 18000 })
    await page
      .getByText("记录首个 token 的返回时间。", { exact: true })
      .first()
      .waitFor({ timeout: 10000 })
    await page.getByText("HBM 带宽与批处理", { exact: true }).first().waitFor({ timeout: 5000 })
    await page.getByText("工程笔记", { exact: true }).first().waitFor({ timeout: 5000 })
    assert.match(await page.locator("pre").first().innerText(), /latency_ms/)
    await page.evaluate(() => document.fonts.ready)
    await page.waitForTimeout(800)
    assert.equal(await page.getByText("HBM 带宽与批处理", { exact: true }).count(), 1)
    await page.screenshot({ path: join(output, target + ".png"), animations: "disabled" })
    if (target === "web") await page.goto(origin + "/settings/about")
    else
      await page.evaluate(() => {
        location.hash = "/settings/about"
      })
    const source = page.locator('a[href$="/folo-source.zip"]')
    await source.waitFor({ timeout: 6000 })
    assert.equal(
      new URL(await source.getAttribute("href"), origin).href,
      origin + "/folo-source.zip",
    )
    const archive = await fetch(origin + "/folo-source.zip")
    assert.equal(archive.status, 200)
    const zip = Buffer.from(await archive.arrayBuffer())
    assert.equal(zip.readUInt32LE(0), 0x04034b50)
    assert.ok(zip.includes(Buffer.from("client/LICENSE")))
    assert.ok(zip.includes(Buffer.from("client/pnpm-lock.yaml")))
    assert.equal(zip.includes(Buffer.from("client/icons/mgc/")), false)
    assert.deepEqual(await page.evaluate(() => [innerWidth, innerHeight, navigator.language]), [
      1440,
      900,
      "zh-CN",
    ])
    console.log(target, "1440x900 zh-CN ✓")
  } catch (error) {
    console.error(page.url(), (await page.locator("body").innerText()).slice(0, 600))
    await page.screenshot({ path: join(output, target + "-error.png") })
    throw error
  }
}

await mkdir(output, { recursive: true })
const server = await startFixture(join(desktop, "out/web"))
try {
  if (!process.argv.includes("--electron-only")) {
    const browser = await chromium.launch({ channel: "chrome", args })
    try {
      await verify(await browser.newPage({ viewport, locale: "zh-CN" }), "web")
    } finally {
      await browser.close()
    }
  }
  if (!process.argv.includes("--web-only")) {
    const userDataDir = await mkdtemp(join(tmpdir(), "folo-baseline-"))
    let app
    try {
      app = await _electron.launch({
        executablePath: require("electron"),
        cwd: desktop,
        args: [".", ...args],
        env: {
          ...process.env,
          NODE_ENV: "test",
          VITE_API_URL: origin,
          VITE_WEB_URL: origin,
          FOLO_E2E_USER_DATA_DIR: userDataDir,
        },
      })
      await verify(await app.firstWindow(), "electron")
    } finally {
      await app?.close()
      await rm(userDataDir, { recursive: true, force: true, maxRetries: 5 })
    }
  }
} finally {
  server.close()
  server.closeAllConnections()
}
