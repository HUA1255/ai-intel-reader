import assert from "node:assert/strict"
import { join } from "node:path"

export async function verifyAI(page, target, output, api, items) {
  const button = (name) => page.getByRole("button", { name, exact: true })
  const article = page.getByTestId("entry-render")
  const original = article.getByText("Python 示例", { exact: true })
  const brief = article.getByTestId("reader-brief")
  const item = items.find((row) => row.url.endsWith("/research/" + target))
  const path = "items/" + item.id
  const initial = await api(path)
  assert.equal(initial.content_status, "pending")
  assert.equal(initial.summary, "Alignment")
  const calls = () => api("test/ai")
  const before = await calls()
  const open = (title) => page.locator("[data-entry-id]").getByText(title, { exact: true }).click()
  const expectInactive = async (expected) => {
    await page.waitForTimeout(1100) // Beyond the automatic request debounce.
    assert.deepEqual(await calls(), expected)
    assert.equal(await brief.count(), 0)
    assert.equal(await article.getByText("摘要不可用").count(), 0)
  }

  await open(item.title)
  if (process.argv.includes("--disabled")) {
    await button("获取正文").waitFor()
    await expectInactive({ requests: [], downloads: [], briefs: [] })
    await open("推理代码示例")
    await original.waitFor()
    await expectInactive(before)
    assert.equal(await button("文章助手").count(), 0)
    assert.equal(await button("摘要与标签").count(), 0)
    console.log(target, "article AI disabled PASS")
    return
  }
  const title = article.getByText(item.title, { exact: true }).filter({ visible: true }).first()
  const body = article.getByText("We tested the same prompts in two independent runs.", { exact: true })
  await brief.getByText("中文摘要", { exact: false }).first().waitFor()
  await brief.getByText("研究人员用相同的一组提示词", { exact: false }).waitFor()
  await brief.getByText("核心要点", { exact: true }).waitFor()
  assert.deepEqual(await brief.getByRole("listitem").allTextContents(), [
    "两轮测试使用相同的提示词。",
    "评审人员手动复核分歧。",
    "各项任务分别报告一致率。",
  ])
  for (const tag of ["#模型评估", "#一致性"]) await brief.getByText(tag, { exact: true }).waitFor()
  await body.waitFor()
  await title.waitFor()
  await page.evaluate(() => document.fonts.ready)
  const [heading, card, text] = await Promise.all([title, brief, body].map((node) => node.boundingBox()))
  assert.ok(heading.y < card.y && card.y < text.y)
  await page.screenshot({ path: join(output, target + "-brief.png"), animations: "disabled" })
  const ready = await api(path)
  assert.equal(ready.content_status, "ready")
  assert.equal(ready.revision, 1)
  const request = { path: "/api/v1/" + path + "/ai", task: "brief", language: "zh-CN" }
  const first = {
    requests: [...before.requests, request],
    downloads: [...before.downloads, item.url],
    briefs: [...before.briefs, item.title],
  }
  assert.deepEqual(await calls(), first)
  await page.reload()
  await brief.getByText("已缓存", { exact: false }).waitFor()
  await body.waitFor()
  const cached = { ...first, requests: [...first.requests, request] }
  assert.deepEqual(await calls(), cached)
  const openSettings = async () => {
    await page.getByTestId("subscription-discover-trigger").click()
    await page.getByTestId("settings-tab-ai").click({ timeout: 6000 })
  }
  await button("文章助手").waitFor()
  await openSettings()
  const automatic = page.getByRole("switch", { name: "打开文章时自动生成中文摘要" })
  assert.equal(await automatic.getAttribute("aria-checked"), "true")
  if (target === "web") {
    const conflict = Promise.withResolvers()
    await page.route("**" + request.path, async (route) => {
      await conflict.promise
      await route.fulfill({ status: 409, json: { detail: "正文已更新，请重新打开文章" } })
    }, { times: 1 })
    await page.getByLabel("模型 ID").fill("mock-next")
    await button("保存设置").click()
    await page.getByText("设置已保存", { exact: true }).waitFor()
    await page.keyboard.press("Escape")
    await page.getByTestId("settings-tab-ai").waitFor({ state: "detached" })
    await brief.getByText("生成中…", { exact: true }).waitFor({ timeout: 5000 })
    await button("更新正文").and(page.locator(":disabled")).waitFor({ timeout: 5000 })
    assert.equal(await page.getByText("正在获取正文…", { exact: true }).count(), 0)
    conflict.resolve()
    await brief.getByRole("button", { name: "重试" }).click({ timeout: 5000 })
    await brief.getByText("研究人员用相同的一组提示词", { exact: false }).waitFor()
    cached.requests.push(request)
    cached.briefs.push(item.title)
    assert.deepEqual(await calls(), cached)
    await openSettings()
  }
  await automatic.click()
  await page.keyboard.press("Escape")
  await page.getByTestId("settings-tab-ai").waitFor({ state: "detached" })
  await open("推理代码示例")
  await original.waitFor()
  await page.reload()
  await original.waitFor()
  await expectInactive(cached)
  assert.match(await article.locator("pre").first().innerText(), /print\("hello"\)/)
  await openSettings()
  assert.equal(await automatic.getAttribute("aria-checked"), "false")
  const toggle = page.getByRole("switch", { name: "启用文章助手" })
  await toggle.click()
  await button("清除密钥").click()
  await button("保存设置").click()
  await page.getByText("设置已保存", { exact: true }).waitFor()
  await page.keyboard.press("Escape")
  await page.getByTestId("settings-tab-ai").waitFor({ state: "detached" })
  await button("文章助手").waitFor({ state: "hidden" })
  await openSettings()
  await page.getByLabel("模型 ID").fill("glm-5.3-flash")
  const key = page.getByLabel("API 密钥", { exact: true })
  assert.equal(await key.inputValue(), "")
  await key.fill("sample-only-model")
  await page.getByLabel("每日请求上限").fill("30")
  await button("测试连接").click()
  await page.getByText("连接成功", { exact: true }).waitFor()
  await toggle.click()
  await button("保存设置").click()
  await page.getByText("设置已保存", { exact: true }).waitFor()
  assert.equal(await key.inputValue(), "")
  assert.equal(
    await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]).includes("sample-only-model")),
    false,
  )
  await page.screenshot({ path: join(output, target + "-ai-settings.png"), animations: "disabled" })
  await page.keyboard.press("Escape")
  await page.getByTestId("settings-tab-ai").waitFor({ state: "detached" })
  await button("文章助手").click()
  await button("译题").click()
  await article.getByText("Title translation", { exact: true }).waitFor()
  await button("双语全文").click()
  await article.getByText("Translated Python example", { exact: true }).waitFor()
  await original.waitFor()
  await page.screenshot({ path: join(output, target + "-bilingual.png"), animations: "disabled" })
  await button("摘要与标签").click()
  await article.getByText("这段代码打印问候语。", { exact: true }).waitFor()
  await article.getByText("#Python", { exact: true }).waitFor()
  await article.getByText("产业相关度参考 40/100", { exact: false }).waitFor()
  await original.waitFor()
  await button("文章问答").click()
  await article.getByPlaceholder("针对这篇文章提问").fill("What is printed?")
  await button("提问").click()
  await article.getByText('Example answer <img src="sample">', { exact: true }).waitFor()
  assert.equal(await article.locator('img[src="sample"]').count(), 0)
  await article.getByPlaceholder("针对这篇文章提问").fill("throttle " + target)
  await button("提问").click()
  await article.getByText("模型请求受限。", { exact: false }).waitFor()
  await original.waitFor()
  await page.waitForTimeout(1100)
  await button("重试").click()
  await article.getByText("Retry succeeded", { exact: true }).waitFor()
  if (target === "electron" && process.argv.includes("--slow")) {
    await article.getByPlaceholder("针对这篇文章提问").fill("slow response")
    await button("提问").click()
    await article.getByText("Slow answer", { exact: true }).waitFor({ timeout: 40000 })
  }
  await button("仅原文").click()
  await article.getByRole("region", { name: "文章助手" }).waitFor({ state: "hidden" })
  await original.waitFor()
  await article.getByText("Example answer", { exact: false }).waitFor({ state: "hidden" })
  console.log(target, "article AI PASS")
}
