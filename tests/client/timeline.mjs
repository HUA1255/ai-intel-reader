import { createRequire } from "node:module"
import assert from "node:assert/strict"

const require = createRequire(new URL("../../client/apps/desktop/package.json", import.meta.url))
const { chromium } = require("playwright")
const browser = await chromium.launch({
  channel: "chrome",
  args: ["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
})
try {
  const page = await browser.newPage({ locale: "zh-CN", viewport: { width: 1440, height: 900 } })
  page.setDefaultTimeout(15000)
  const cursors = []
  let offline = true
  await page.route("**/api/v1/items?*", async (route) => {
    const url = new URL(route.request().url())
    if (url.searchParams.get("view") === "all") {
      url.searchParams.set("limit", "15")
      const cursor = url.searchParams.get("cursor")
      cursors.push(cursor)
      if (cursor && offline) return route.abort("connectionfailed")
    }
    return route.continue({ url: url.toString() })
  })
  await page.goto("http://127.0.0.1:18100")
  const input = page.locator("input[type=password]")
  await input.fill("sample-reader-only")
  await input.press("Enter")
  const text = (name) => page.getByText(name, { exact: true }).first()
  await text("Example 51").waitFor()
  await page.waitForFunction(() => document.querySelectorAll('button[data-sub="all"]').length === 1)
  await page.getByRole("button", { name: "全部动态", exact: true }).click()
  await page.waitForURL("**/articles/all/pending")
  await page.waitForTimeout(500)
  const row = page.locator("[data-entry-id]").first()
  await row.waitFor()
  const scroller = await row.evaluateHandle((element) => {
    let node = element.parentElement
    while (node && !["scroll", "auto"].includes(getComputedStyle(node).overflowY)) node = node.parentElement
    return node
  })
  const bottom = () => scroller.evaluate((el) => { el.scrollTop = el.scrollHeight })
  await bottom()
  const retry = page.getByRole("button", { name: "重试", exact: true })
  await retry.waitFor().catch(async (error) => {
    console.error("page requests", cursors.length, (await page.locator("body").innerText()).slice(0, 500))
    throw error
  })
  assert.ok(cursors.some(Boolean))
  offline = false
  await retry.click()
  await text("Example 36").waitFor()
  assert.equal(cursors.at(-2), cursors.at(-1))
  await bottom()
  await text("Example 21").waitFor()
  await bottom()
  await text("Example 6").waitFor()
  await bottom()
  await text("推理代码示例").waitFor()
  await text("AI 芯片与 HBM").waitFor()
  assert.equal(new Set(cursors).size, 4)
  assert.equal(await page.locator("[data-entry-id]").evaluateAll((rows) => {
    return new Set(rows.map((row) => row.dataset.entryId)).size === rows.length
  }), true)
  await text("推理代码示例").scrollIntoViewIfNeeded()
  await page.waitForTimeout(500)
  const top = await scroller.evaluate((el) => el.scrollTop)
  assert.ok(top > 500)
  await text("推理代码示例").click()
  await page.locator("pre").first().waitFor()
  await page.goBack()
  await page.waitForURL("**/articles/all/pending")
  await text("推理代码示例").waitFor()
  await page.waitForTimeout(500)
  const restored = await scroller.evaluate((el) => el.scrollTop)
  assert.ok(Math.abs(restored - top) < 5, `Scroll offset ${top} → ${restored}`)
  console.log("PASS: Web multi-page retry, cursor, scroll restoration")
} finally {
  await browser.close()
}
