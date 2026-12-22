import assert from "node:assert/strict"
import { articleFeed } from "./sidebar.mjs"
import { expectSaved } from "./state.mjs"

export async function verifyReview({ page, target, api, origin, token, viewport }) {
  const selected = process.argv[process.argv.indexOf("--review") + 1]
  const sources = (await api("sources")).sources
  const feed = sources.find((s) => s.title === "计算实验室")
  const other = sources.find((s) => s.title === "Other feed")
  const others = (await api("items?source=" + other.id)).items
  for (const item of others) await api("me/items/" + item.id, { read: false })
  const items = (await api("items?source=" + feed.id + "&limit=100")).items
  assert.equal(items.length, 51)
  await api("me/settings", { view: "featured", timeline: "articles", subscription_views: { [feed.id]: 0 } })
  const first = items[0]
  const last = items.at(-1)
  await api("me/items/" + first.id, { read: false, starred: false })
  await api("me/items/" + last.id, { read: false, starred: true, later: true })
  page.setDefaultTimeout(10000)
  await page.setViewportSize(viewport)
  if (target === "web") await page.goto(origin)
  const login = page.locator("input[type=password]")
  await login.fill(token)
  await login.press("Enter")
  await page.waitForURL("**/articles/featured/pending")
  await page.getByText("今天的精选就到这里", { exact: true }).waitFor()
  await page.waitForFunction(() => document.querySelectorAll('button[data-sub="all"]').length === 1)
  if (selected === "focus" || selected === "all") {
    for (const timeline of ["featured", "all"]) {
      if (timeline === "all") {
        await page.getByRole("button", { name: "查看全部动态", exact: true }).click()
        await page.waitForURL("**/articles/all/pending")
      }
      const row = page.locator(`[data-entry-id="${first.id}"]`).first()
      await row.waitFor()
      const ids = () => page.locator("[data-entry-id]").evaluateAll((rows) => rows.map((r) => r.dataset.entryId))
      const before = await ids()
      for (const state of [true, false]) {
        await api("me/items/" + first.id, { read: state, starred: state })
        await page.evaluate(() => window.dispatchEvent(new Event("focus")))
        await row.locator(".i-mgc-star-cute-fi").first().waitFor({ state: state ? "visible" : "hidden", timeout: 5000 })
        if (timeline === "all") {
          await row.locator('[class*="before:bg-accent"]').waitFor({ state: state ? "hidden" : "visible" })
        }
        assert.deepEqual(await ids(), before)
      }
    }
    console.log(target, "PASS: focus keeps timeline order and updates read/starred")
  }
  if (selected === "batch" || selected === "all") {
    const sidebar = page.locator("#feeds-area")
    const source = await articleFeed(page, feed)
    await source.click()
    await page.waitForURL("**/articles/" + feed.id + "/pending")
    await page.getByText(first.title, { exact: true }).first().waitFor()
    await page.waitForTimeout(600)
    await page.keyboard.press("Control+Shift+a")
    await page.getByText("确认将全部标记为已读？", { exact: true }).first().waitFor()
    await expectSaved(api, "items/" + last.id, { read: true }, 8000)
    const after = (await api("items?source=" + feed.id + "&limit=100")).items
    assert.equal(after.filter((row) => row.read).length, 51)
    assert.ok(after.at(-1).starred && after.at(-1).later)
    assert.equal((await api("items?source=" + other.id + "&state=unread")).items.length, 2)
    await sidebar.locator('[data-sub^="feed-category-"]').getByText(feed.category, { exact: true }).click()
    await page.waitForURL("**/articles/folder-*/pending")
    await page.getByRole("button", { name: "全部标记为已读", exact: true }).first().click()
    await expectSaved(api, "items?state=unread", { items: [] }, 8000)
    console.log(target, "PASS: scoped read all, feed and category")
  }
  if (selected === "views" || selected === "all") {
    await page.getByTestId("timeline-tab-pictures").click()
    await page.waitForURL("**/pictures/all/pending")
    await page.getByTestId("timeline-tab-videos").click()
    await page.waitForURL("**/videos/all/pending")
    await page.waitForTimeout(800)
    assert.equal(await page.locator("[data-entry-id]").count(), 0)
    await page.getByTestId("subscription-discover-trigger").click()
    const panel = page.getByTestId("reader-sources")
    const select = panel.locator("li").filter({ hasText: feed.title }).getByRole("combobox")
    await select.selectOption({ label: "视频" })
    await page.waitForFunction((title) => {
      const select = [...document.querySelectorAll('[data-testid=reader-sources] select')]
        .find((s) => s.getAttribute("aria-label") === title)
      return select?.value === "3" && !select.disabled
    }, feed.title)
    await page.keyboard.press("Escape")
    await page.getByText(first.title, { exact: true }).first().waitFor()
    await page.getByTestId("timeline-tab-articles").click()
    await page.waitForURL("**/articles/all/pending")
    await page.getByText("AI 芯片与 HBM", { exact: true }).first().waitFor()
    assert.equal(await page.getByText(first.title, { exact: true }).count(), 0)
    await page.getByTestId("timeline-tab-videos").click()
    await page.waitForURL("**/videos/all/pending")
    await expectSaved(api, "me", { settings: { timeline: "videos", view: "all" } })
    if (target === "web") await page.goto(origin)
    else {
      await page.evaluate(() => { window.location.hash = "/" })
      await page.reload()
    }
    await page.waitForURL("**/videos/all/pending")
    await page.getByText(first.title, { exact: true }).first().waitFor()
    console.log(target, "PASS: subscription view and resume")
  }
}
