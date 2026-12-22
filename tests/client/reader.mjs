import { createRequire } from "node:module"
import { join } from "node:path"
import { mkdtemp, rm, mkdir, readFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { fileURLToPath } from "node:url"
import assert from "node:assert/strict"
import { verifyLocalTabs } from "./local-tabs.mjs"
import { articleFeed } from "./sidebar.mjs"
import { expectSaved } from "./state.mjs"

const desktop = fileURLToPath(new URL("../../client/apps/desktop/", import.meta.url))
const require = createRequire(join(desktop, "package.json"))
const { chromium, _electron } = require("playwright")
const output = join(desktop, "out/reader")
const viewport = { width: 1440, height: 900 }
const recovery = process.argv.includes("--recovery")
const search = process.argv.includes("--search")
const discovery = process.argv.includes("--discovery")
const copy = process.argv.includes("--copy")
const topics = process.argv.includes("--topics")
const dashboard = process.argv.includes("--dashboard")
const cleanup = process.argv.includes("--cleanup")
const port = cleanup ? 28024 : dashboard ? 18126 : copy ? 21300 : topics ? 18125 : discovery ? 18119 : search ? 18111 : recovery ? 38707 : 18000
const origin = `http://127.0.0.1:${Number(process.env.AI_READER_E2E_PORT ?? port)}`
const args = [
  "--lang=zh-CN",
  "--force-device-scale-factor=1",
  "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
]
const token = "sample-reader-only"
async function api(path, changes) {
  const response = await fetch(origin + "/api/v1/" + path, {
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json",
    },
    method: changes ? "PATCH" : "GET",
    body: JSON.stringify(changes),
  })
  assert.ok(response.ok, path + " HTTP " + response.status)
  return response.json()
}

async function exportOpml(page, panel, electron) {
  const button = panel.getByRole("button", { name: "导出 OPML" })
  if (electron) {
    // Electron reports native downloads to its Session. Save in the test profile.
    const { app, path } = electron
    const owner = await app.browserWindow(page)
    await owner.evaluate((window, path) => {
      window.download = new Promise((resolve) => {
        window.webContents.session.once("will-download", (_, item) => {
          item.setSavePath(path)
          item.once("done", (_, state) => resolve(state))
        })
        setTimeout(() => resolve("timeout"), 12000)
      })
    }, path)
    await button.click()
    assert.equal(await owner.evaluate((window) => window.download), "completed")
    return readFile(path, "utf-8")
  }
  const downloading = page.waitForEvent("download")
  await button.click()
  const file = await (await downloading).createReadStream()
  let xml = ""
  for await (const chunk of file) xml += chunk
  return xml
}

async function verifyRecovery(page, target) {
  const { sources } = await api("sources")
  assert.equal(sources.length, 1)
  const { items } = await api("items")
  const item = items.find((row) => row.content_status === "pending" && row.url.startsWith("https://openai.com/index/"))
  assert.ok(item)
  const path = "items/" + item.id
  await page.setViewportSize(viewport)
  if (target === "web") await page.goto(origin)
  const login = page.locator("input[type=password]")
  await login.fill(token)
  await login.press("Enter")
  const feed = await articleFeed(page, sources[0])
  await feed.click()
  await page.waitForURL("**/articles/" + sources[0].id + "/pending")
  await page.getByText(item.title, { exact: true }).first().click()
  const article = page.getByTestId("entry-render")
  const link = article.getByRole("link", { name: "打开原文", exact: true })
  await link.waitFor({ timeout: 7000 })
  assert.equal(await link.getAttribute("href"), item.url)
  await page.keyboard.press("s")
  await page.locator(".i-mgc-star-cute-fi.text-orange-500").last().waitFor()
  await expectSaved(api, path, { read: true, starred: true })
  const action = article.getByRole("button", { name: "获取正文", exact: true })
  if (target === "web") {
    await page.route(origin + "/api/v1/" + path + "/fetch-content", (route) => route.abort(), { times: 1 })
    await action.click()
    await article.getByRole("button", { name: "重试", exact: true }).click()
  } else {
    await action.click()
  }
  await article.getByText("更新正文", { exact: true }).waitFor({ timeout: 50000 })
  const body = await api(path)
  assert.ok(body.read && body.starred && body.id === item.id && body.revision === 1)
  assert.ok(body.content.length > 500 && body.content_status === "ready")
  const paragraph = await page.evaluate((html) => {
    const doc = new DOMParser().parseFromString(html, "text/html")
    return [...doc.querySelectorAll("p")].map((p) => p.textContent.trim()).find((text) => text.length > 80)
  }, body.content)
  assert.ok(paragraph)
  const quote = paragraph.slice(0, 65)
  await article.getByText(quote, { exact: false }).first().waitFor()
  await page.reload()
  await article.getByText(quote, { exact: false }).first().waitFor()
  await page.locator(".i-mgc-star-cute-fi.text-orange-500").last().waitFor()
  await page.evaluate(() => document.fonts.ready)
  await page.waitForTimeout(800)
  await page.screenshot({ path: join(output, target + "-recovery.png"), animations: "disabled" })
  console.log(new Date().toISOString(), target, item.url, item.published_at, body.content.length, "PASS")
}

async function verify(page, target, electron) {
  if (process.argv.includes("--icons")) {
    const { verifyIcons } = await import("./icons.mjs")
    return verifyIcons({ page, target, api, origin, token, viewport })
  }
  if (process.argv.includes("--media")) {
    const external = []
    page.on("request", (request) => {
      const url = new URL(request.url())
      if (/^https?:/.test(url.protocol) && url.origin !== origin) external.push(url.origin)
    })
    await page.setViewportSize(viewport)
    if (target === "web") await page.goto(origin)
    const login = page.locator("input[type=password]")
    await login.fill(token)
    await login.press("Enter")
    const { sources } = await api("sources")
    await (await articleFeed(page, sources[0])).click()
    await page.waitForURL("**/articles/" + sources[0].id + "/pending")
    const { items } = await api("items")
    const item = items.find((row) => row.title === "推理代码示例")
    const row = page.locator('[data-entry-id="' + item.id + '"]')
    const images = 'img[src^="data:image/png;"]'
    const thumbnail = row.locator('[data-state="loaded"] ' + images)
    await thumbnail.waitFor({ timeout: 8000 })
    assert.equal(await page.locator('[data-entry-id] [data-state="loaded"] ' + images).count(), 1)
    assert.equal(await thumbnail.evaluate((img) => img.naturalWidth), 96)
    await row.locator(":scope > a").press("Enter")
    await page.waitForURL("**/articles/" + sources[0].id + "/" + item.id)
    const article = page.getByTestId("entry-render")
    await article.locator("img[alt=chart]").waitFor()
    await article.locator('[data-state="loaded"] ' + images).nth(1).waitFor()
    assert.equal(await article.locator(images).count(), 2)
    assert.deepEqual(await article.locator(images).evaluateAll((list) => list.map((img) => img.naturalWidth)), [96, 120])
    await article.locator('a[href$="/broken.png"]').waitFor()
    await article.locator("img[alt=chart]").click()
    await page.locator("[data-image-container] " + images).waitFor()
    assert.deepEqual(external, [])
    console.log(target, "PASS media")
    return
  }
  if (process.argv.includes("--review")) {
    const { verifyReview } = await import("./review.mjs")
    try {
      await verifyReview({ page, target, api, origin, token, viewport })
    } catch (error) {
      console.error(page.url(), (await page.locator("body").innerText()).slice(0, 600))
      await page.screenshot({ path: join(output, target + "-review-error.png") })
      throw error
    }
    return
  }
  if (dashboard) {
    const { verifyDashboard } = await import("./dashboard.mjs")
    try {
      await verifyDashboard({ page, target, api, origin, token, output, viewport })
    } catch (error) {
      await page.screenshot({ path: join(output, target + "-dashboard-error.png") })
      throw error
    }
    return
  }
  if (copy) {
    const { verifyCopy } = await import("./copy.mjs")
    await verifyCopy({ page, target, api, origin, token, output, viewport })
    return
  }
  if (topics) {
    const { verifyTopics } = await import("./topics.mjs")
    try {
      await verifyTopics({ page, target, api, origin, token, output, viewport })
    } catch (error) {
      console.error(page.url(), (await page.locator("body").innerText()).slice(0, 700))
      await page.screenshot({ path: join(output, target + "-topics-error.png") })
      throw error
    }
    return
  }
  if (process.argv.includes("--layout")) {
    const { verifyLayout } = await import("./layout.mjs")
    try {
      await verifyLayout({ page, target, api, origin, token, output, viewport })
    } catch (error) {
      console.error(page.url(), (await page.locator("body").innerText()).slice(0, 500))
      await page.screenshot({ path: join(output, target + "-layout-error.png") })
      throw error
    }
    return
  }
  if (discovery) {
    if (target === "web") await page.goto(origin)
    const login = page.locator("input[type=password]")
    await login.fill(token)
    await login.press("Enter")
    await page.getByTestId("subscription-discover-trigger").click()
    const panel = page.getByTestId("reader-sources")
    await panel.getByText("发现新来源", { exact: true }).click({ timeout: 8000 })
    for (const kind of ["hide", "keep"]) {
      const domain = kind + "-" + target + ".invalid"
      const candidate = panel.getByTestId("candidate-" + domain)
      const link = candidate.getByRole("link")
      assert.equal(await link.getAttribute("href"), "https://" + domain + "/story")
      if (kind === "hide") {
        await candidate.getByRole("button", { name: "不再提示" }).click()
      } else {
        await candidate.locator("input[type=url]").fill("https://" + domain + "/rss")
        await candidate.getByRole("button", { name: "确认订阅" }).click()
      }
      await candidate.waitFor({ state: "detached" })
    }
    console.log(target, "PASS discovery")
    return
  }
  if (search) {
    const { verifySearch } = await import("./search.mjs")
    try {
      await verifySearch({ page, target, origin, token, output, viewport })
    } catch (error) {
      console.error(page.url(), (await page.locator("body").innerText()).slice(0, 600))
      await page.screenshot({ path: join(output, target + "-search-error.png") })
      throw error
    }
    return
  }
  if (recovery) {
    try {
      await verifyRecovery(page, target)
    } catch (error) {
      console.error(target, page.url(), (await page.getByTestId("entry-render").allTextContents()).join().slice(0, 250))
      await page.screenshot({ path: join(output, target + "-recovery-error.png") })
      throw error
    }
    return
  }
  const ai = process.argv.includes("--ai")
  const sources = (await api("sources")).sources
  assert.equal(sources.length, ai ? 2 : 1)
  assert.ok(sources.some((source) => source.title === "计算实验室"))
  // Start each fresh client from the same view, even after the other client changes it.
  await api("me/settings", { view: "featured" })
  const { items } = await api("items")
  assert.equal(items.length, ai ? 4 : 2)
  for (const item of items) await api("me/items/" + item.id, { read: false, starred: false, later: false })
  page.setDefaultTimeout(12000)
  const external = []
  page.on("request", (req) => {
    const url = new URL(req.url())
    if (/^https?:/.test(url.protocol) && url.origin !== origin) external.push(url.origin)
  })
  page.on("pageerror", (error) => console.error(error.message))
  page.on("console", (msg) => {
    if (msg.type() === "error") console.error(msg.text().slice(0, 260))
  })
  await page.emulateMedia({ colorScheme: "light" })
  await page.setViewportSize(viewport)
  try {
    if (target === "web") await page.goto(origin)
    const login = page.locator("input[type=password]")
    await login.fill("invalid-reader")
    await login.press("Enter")
    await page.getByRole("alert").first().waitFor()
    assert.equal(await page.getByText("推理代码示例", { exact: true }).count(), 0)
    await login.fill(token)
    await page.locator("input[type=password]").press("Enter")
    await page.waitForURL("**/articles/featured/pending")
    await page.getByText("今天的精选就到这里", { exact: true }).waitFor()
    const unreadDot = page.locator('[data-entry-id] [class*="before:bg-accent"]')
    assert.equal(await unreadDot.count(), 0)
    assert.equal(await page.locator("[data-entry-id]").count(), items.length)
    if (ai) {
      const { verifyAI } = await import("./ai.mjs")
      await verifyAI(page, target, output, api, items)
      assert.deepEqual(external, [])
      return
    }
    await page.getByRole("button", { name: "查看全部动态", exact: true }).click()
    await page.waitForURL("**/articles/all/pending")
    await page.getByText("AI 芯片与 HBM", { exact: true }).first().waitFor()
    // Electron can still be animating the outgoing timeline beside Articles.
    await page.waitForFunction(() => document.querySelectorAll('button[data-sub="featured"]').length === 1)
    await page.getByRole("button", { name: "今日精选", exact: true }).click()
    await page.getByText("今天的精选就到这里", { exact: true }).waitFor()
    const source = await articleFeed(page, sources[0])
    await source.click()
    await page.waitForURL("**/articles/" + sources[0].id + "/pending")
    await page.waitForTimeout(700)
    await page.getByText("推理代码示例", { exact: true }).first().click()
    await page.getByText("Python 示例", { exact: true }).first().waitFor()
    assert.match(await page.locator("pre").first().innerText(), /print\("hello"\)/)
    if (cleanup) {
      if (target === "web") await page.context().setOffline(true)
      const response = await fetch(origin + "/api/v1/sources/" + sources[0].id, {
        method: "DELETE", headers: { Authorization: "Bearer " + token },
      })
      assert.equal(response.status, 204)
      if (target === "web") {
        assert.ok(await page.locator("pre").first().isVisible())
        await page.context().setOffline(false)
      } else {
        await page.evaluate(() => window.dispatchEvent(new Event("focus")))
      }
      await page.waitForURL("**/articles/*/pending")
      await page.locator("pre").first().waitFor({ state: "hidden" })
      await page.getByText("推理代码示例", { exact: true }).first().waitFor({ state: "hidden" })
      assert.deepEqual(external, [])
      console.log(target, "PASS: removed entry no longer displayed")
      return
    }
    await page.evaluate(() => document.fonts.ready)
    await page.waitForTimeout(800)
    await page
      .locator("#feeds-area")
      .getByText("计", { exact: true })
      .first()
      .waitFor({ timeout: 2000 })
    await page.screenshot({
      path: join(output, target + ".png"),
      animations: "disabled",
    })
    const code = items.find((item) => item.title === "推理代码示例")
    const detail = page.url()
    assert.ok(detail.endsWith("/articles/" + sources[0].id + "/" + code.id))
    await expectSaved(api, "items/" + code.id, { read: true })
    assert.equal((await api("sources")).sources[0].unread, 1)
    const star = page.locator(".i-mgc-star-cute-fi.text-orange-500").last()
    for (const expected of [true, false]) {
      await page.keyboard.press("s")
      await expectSaved(api, "items/" + code.id, { starred: expected })
    }
    if (target === "web") {
      // Playwright forces all tabs into focus by default. Let Chromium deliver real focus events.
      const session = await page.context().newCDPSession(page)
      await session.send("Emulation.setFocusEmulationEnabled", { enabled: false })
      for (const expected of [true, false]) {
        const second = await page.context().newPage()
        await second.bringToFront()
        await api("me/items/" + code.id, { starred: expected })
        const fetched = page.waitForResponse(
          (response) => response.url().includes("/api/v1/items?"),
          { timeout: 3000 },
        )
        await page.bringToFront()
        await fetched
        await second.close()
        await star.waitFor({ state: expected ? "visible" : "hidden", timeout: 4000 })
      }
      const endpoint = origin + "/api/v1/me/items/" + code.id
      await page.route(endpoint, (route) => route.abort("connectionfailed"), {
        times: 1,
      })
      await page.keyboard.press("s")
      await star.waitFor({ state: "visible", timeout: 2000 })
      await star.waitFor({ state: "hidden", timeout: 2500 })
      assert.equal((await api("items/" + code.id)).starred, false)
    }
    await page.reload()
    await page.locator("pre").first().waitFor()
    assert.equal(page.url(), detail)
    await page.locator("#feeds-area").getByText("1", { exact: true }).first().waitFor()
    await page.waitForTimeout(850)
    await page.getByText("AI 芯片与 HBM", { exact: true }).first().click()
    await page.locator("table td").filter({ hasText: "HBM" }).first().waitFor()
    await page.goBack()
    await page.locator("pre").first().waitFor()
    assert.equal(page.url(), detail)
    const later = page.getByRole("button", { name: "加入稍后读", exact: true })
    const remove = page.getByRole("button", { name: "移出稍后读", exact: true })
    if (target === "web") {
      await page.context().setOffline(true)
      await api("me/items/" + code.id, { later: true, starred: true })
      await page.context().setOffline(false)
      await remove.waitFor()
      await star.waitFor()
      await remove.click()
      await later.waitFor()
      const removed = await api("items/" + code.id)
      assert.equal(removed.later, false)
      assert.equal(removed.starred, true)
      await page.locator("pre").first().click()
      await page.keyboard.press("s")
      await star.waitFor({ state: "hidden" })
      await expectSaved(api, "items/" + code.id, { starred: false, later: false })
    }
    await later.click()
    await remove.waitFor()
    const saved = await api("items/" + code.id)
    assert.equal(saved.later, true)
    assert.equal(saved.starred, false)
    await page.getByRole("button", { name: "稍后读", exact: true }).click()
    await page.waitForURL("**/articles/later/pending")
    await page.getByText("推理代码示例", { exact: true }).first().click()
    await page.locator("pre").first().waitFor()
    await page.reload()
    await remove.click()
    await later.waitFor()
    assert.deepEqual((await api("items?state=later")).items, [])
    await page.getByRole("button", { name: "已读", exact: true }).click()
    await page.waitForURL("**/articles/read/pending")
    await page.getByText("推理代码示例", { exact: true }).first().waitFor()
    await page.getByTestId("subscription-discover-trigger").click()
    const panel = page.getByTestId("reader-sources")
    await panel.getByRole("button", { name: "暂停", exact: true }).click()
    await panel.getByRole("button", { name: "恢复", exact: true }).waitFor()
    assert.equal((await api("sources")).sources[0].paused, true)
    assert.equal((await api("items")).items.length, 2)
    await panel.getByRole("button", { name: "恢复", exact: true }).click()
    await panel.getByRole("button", { name: "立即刷新" }).click()
    await panel.getByText("刷新成功").first().waitFor()
    const url = "https://example.invalid/" + target
    await panel.locator("input[type=url]").fill(url)
    await panel.getByRole("button", { name: "添加订阅" }).click()
    await panel.getByText("刷新失败 1", { exact: false }).waitFor()
    assert.equal((await api("sources")).sources.length, 2)
    await panel.locator("input[type=file]").setInputFiles({
      name: "sample.opml",
      mimeType: "application/xml",
      buffer: Buffer.from(`<opml><body><outline xmlUrl="${url}"/></body></opml>`),
    })
    await panel.getByText("跳过 1", { exact: false }).waitFor()
    const xml = await exportOpml(page, panel, electron)
    assert.ok(xml.includes(url))
    await panel.locator("li").filter({ hasText: url }).getByRole("button", { name: "删除" }).click()
    await page.getByRole("button", { name: "确认删除" }).click()
    await panel.getByText(url, { exact: true }).first().waitFor({ state: "hidden" })
    assert.equal((await api("sources")).sources.length, 1)
    await verifyLocalTabs(page, target, electron)
    assert.deepEqual(external, [])
    console.log(target, page.url(), "PASS")
  } catch (error) {
    console.error(external, page.url(), (await page.locator("body").innerText()).slice(0, 600))
    await page.screenshot({ path: join(output, target + "-error.png") })
    throw error
  }
}
await mkdir(output, { recursive: true })
if (!process.argv.includes("--electron-only")) {
  const browser = await chromium.launch({ channel: "chrome", args })
  try {
    const context = await browser.newContext({ viewport, locale: "zh-CN" })
    const page = await context.newPage()
    if (process.argv.includes("--device")) {
      const { verifyDevice } = await import("./device.mjs")
      await verifyDevice({ page, withElectron, api, origin, token, viewport, output })
    } else await verify(page, "web")
  } finally {
    await browser.close()
  }
}
if (!process.argv.includes("--web-only") && !process.argv.includes("--device")) {
  await withElectron((page, electron) => verify(page, "electron", electron))
}

async function withElectron(run) {
  const userDataDir = await mkdtemp(join(tmpdir(), "folo-reader-"))
  const app = await _electron.launch({
    executablePath: require("electron"),
    cwd: desktop,
    args: [".", ...args],
    env: {
      ...process.env,
      NODE_ENV: "test",
      FOLO_E2E_USER_DATA_DIR: userDataDir,
    },
  })
  try {
    await run(await app.firstWindow(), { app, path: join(userDataDir, "feeds.opml") })
  } finally {
    await app.close()
    await rm(userDataDir, { recursive: true, force: true, maxRetries: 5 })
  }
}
