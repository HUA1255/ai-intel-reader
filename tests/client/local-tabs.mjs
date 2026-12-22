import assert from "node:assert/strict"

// The sources panel is already open after verifying the OPML round trip.
export async function verifyLocalTabs(page, target, electron) {
  const settings = page.locator("#setting-modal")
  const nav = settings.locator("nav")
  for (const name of ["通用", "外观", "AI", "订阅源", "数据看板", "数据控制", "关于"]) {
    await nav.getByText(name, { exact: true }).waitFor()
  }
  for (const name of ["账户", "计划", "通知", "列表", "CLI"]) {
    assert.equal(await nav.getByText(name, { exact: true }).count(), 0, name)
  }
  if (electron) {
    const labels = await electron.app.evaluate(({ Menu }) =>
      Menu.getApplicationMenu().items.flatMap((item) =>
        item.submenu?.items.map((child) => child.label) ?? [],
      ),
    )
    assert.ok(labels.some((name) => ["快速添加", "Quick Add"].includes(name)))
    assert.ok(!labels.some((name) => ["检查更新", "Check for Updates"].includes(name)))
  }
  await nav.getByText("关于", { exact: true }).click()
  await settings.locator('a[href$="/folo-source.zip"]').waitFor()
  await page.keyboard.press("Escape")
  await settings.waitFor({ state: "detached" })

  await page.getByTestId("reader-settings").click()
  await settings.getByTestId("settings-language-select").waitFor()
  assert.equal(await settings.getByText("AI 操作", { exact: true }).count(), 0)
  assert.equal(await settings.getByText("TTS", { exact: true }).count(), 0)
  await page.keyboard.press("Escape")
  await settings.waitFor({ state: "detached" })

  const path = target === "web" ? "/settings/profile" : "/settings/plan?plan=plus"
  if (target === "web") await page.goto(new URL(path, page.url()).href)
  else {
    await page.evaluate((path) => {
      location.hash = path
    }, path)
  }
  await settings.getByTestId("settings-language-select").waitFor()
  assert.doesNotMatch(await settings.innerText(), /删除账户|双重认证|升级你的计划/)
}
