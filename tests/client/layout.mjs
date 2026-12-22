import assert from "node:assert/strict"
import { join } from "node:path"
import { expectSaved } from "./state.mjs"

export async function verifyLayout({ page, target, api, origin, token, output, viewport }) {
  const narrow = { width: 420, height: 820 }
  page.setDefaultTimeout(12000)
  const shot = async (name) => {
    await page.evaluate(() => document.fonts.ready)
    await page.waitForTimeout(550)
    await page.screenshot({
      path: join(output, target + "-" + name + ".png"),
      animations: "disabled",
    })
  }
  if (process.argv.includes("--resume")) {
    const sample = (await api("items")).items.find(({ title }) => title.includes("HBM"))
    assert.ok(sample.position > 100)
    await page.setViewportSize(viewport)
    if (target === "web") await page.goto(origin)
    const login = page.locator("input[type=password]")
    await login.fill(token)
    await login.press("Enter")
    await page.waitForURL("**/articles/all/pending")
    await page.getByText("AI 芯片与 HBM", { exact: true }).first().waitFor()
    await page.waitForTimeout(700)
    const divider = await page.locator(".cursor-ew-resize").first().boundingBox()
    assert.ok(divider.x > 270)
    assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), "dark")
    assert.equal(
      await page.evaluate(() => getComputedStyle(document.documentElement).fontSize),
      "18px",
    )
    await page.getByText("AI 芯片与 HBM", { exact: true }).first().click()
    await page.waitForFunction((position) => {
      const box = document
        .querySelector("[data-testid=entry-render]")
        ?.closest("[data-radix-scroll-area-viewport]")
      return box?.scrollTop === position
    }, sample.position)
    await shot("resume")
    if (!sample.starred) {
      await page.keyboard.press("s")
      await page.locator(".i-mgc-star-cute-fi.text-orange-500").last().waitFor()
      await expectSaved(api, "items/" + sample.id, { starred: true })
    }
    await page.getByRole("button", { name: "收藏", exact: true }).first().click()
    await page.waitForURL("**/articles/collections/pending")
    await page.getByText("AI 芯片与 HBM", { exact: true }).first().waitFor()
    await shot("starred")
    await page.getByRole("button", { name: "全部动态", exact: true }).click()
    await page.waitForURL("**/articles/all/pending")
    await page.waitForTimeout(600)
    console.log(target, "PASS: server settings and position in a fresh profile")
    return
  }
  await api("me/settings", {
    theme: "light",
    view: "featured",
    appearance: { contentFontSize: 16, uiTextSize: 16 },
    layout: { feedColWidth: 256, entryColWidth: 450 },
  })
  const item = (await api("items")).items.find(({ title }) => title.includes("HBM"))
  await api("me/items/" + item.id, { position: 0 })
  await page.setViewportSize(narrow)
  if (target === "web") await page.goto(origin)
  const login = page.locator("input[type=password]")
  await login.fill(token)
  await login.press("Enter")
  const list = page.locator("[data-entry-id]")
  await list.first().waitFor()
  await shot("narrow-list")
  await page.getByRole("button", { name: "切换侧边栏", exact: true }).first().click()
  await page.getByTestId("reader-search").waitFor()
  await shot("narrow-sidebar")
  await page.mouse.click(390, 380)
  await page.waitForTimeout(350)
  const article = page.getByTestId("entry-render")
  const table = article.locator("table td").filter({ hasText: "HBM" })
  await list.filter({ hasText: "AI 芯片与 HBM" }).first().click()
  await table.waitFor()
  assert.ok((await article.boundingBox()).width > 380)
  await shot("narrow-light")
  await page.getByRole("button", { name: "返回", exact: true }).first().click()
  await list.first().waitFor()
  await page.keyboard.press("Control+k")
  const search = page.locator("[cmdk-input]")
  await page.waitForFunction(() => document.activeElement?.hasAttribute("cmdk-input"))
  await search.fill("推理")
  await page.getByRole("dialog").getByText("推理代码示例").waitFor()
  await shot("narrow-search")
  await search.press("Enter")
  await article.locator("pre").first().waitFor()
  await page.setViewportSize(viewport)
  await shot("wide-code")
  await page.getByRole("button", { name: "全部动态", exact: true }).click()
  await page.waitForURL("**/articles/all/pending")
  await page.waitForTimeout(700)
  await page.getByText("AI 芯片与 HBM", { exact: true }).first().click()
  await table.waitFor()
  await shot("wide-light")
  const scroller = article.locator("xpath=ancestor::*[@data-radix-scroll-area-viewport][1]")
  await scroller.evaluate((el) => {
    el.scrollTop = 180
  })
  await expectSaved(api, "items/" + item.id, { position: 180 })
  await page.reload()
  await table.waitFor()
  await page.waitForFunction(() => {
    const box = document
      .querySelector("[data-testid=entry-render]")
      ?.closest("[data-radix-scroll-area-viewport]")
    return box?.scrollTop === 180
  })
  await page.getByTestId("subscription-discover-trigger").click()
  await page.getByText("外观", { exact: true }).first().click()
  await page.getByText("深色", { exact: true }).first().click()
  await page.getByText("全局字体大小", { exact: true }).locator("..").getByRole("combobox").click()
  await page.getByText("中等", { exact: true }).first().click()
  await shot("settings")
  await page.keyboard.press("Escape")
  await page.waitForTimeout(750)
  const splitter = page.locator(".cursor-ew-resize").first()
  const { x } = await splitter.boundingBox()
  await page.mouse.move(x + 1, 380)
  await page.mouse.down()
  await page.mouse.move(x + 27, 380, { steps: 10 })
  await page.mouse.up()
  await shot("wide-dark")
  assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), "dark")
  const { settings } = await api("me")
  assert.equal(settings.theme, "dark")
  assert.equal(settings.view, "all")
  assert.equal(settings.appearance.contentFontSize, 18)
  assert.ok(settings.layout.feedColWidth > x + 15)
  if (target === "web") await page.goto(origin)
  else
    await page.evaluate(() => {
      location.hash = "/"
    })
  await page.waitForURL("**/articles/all/pending")
  await list.first().waitFor()
  await page.setViewportSize(narrow)
  await shot("narrow-list-dark")
  await page.getByText("AI 芯片与 HBM", { exact: true }).first().click()
  await table.waitFor()
  await shot("narrow-dark")
  console.log(target, "PASS: narrow, search, keyboard, theme, typography, resizing, position, view")
}
