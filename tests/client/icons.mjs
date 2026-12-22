import assert from "node:assert/strict"
import { articleFeed } from "./sidebar.mjs"

export async function verifyIcons({ page, target, api, origin, token, viewport }) {
  page.setDefaultTimeout(12000)
  const external = []
  let iconRequests = 0
  page.on("request", (request) => {
    const url = new URL(request.url())
    if (url.pathname.endsWith("/icon")) iconRequests++
    if (url.protocol.startsWith("http") && url.origin !== origin) external.push(url.origin)
  })
  const [source] = (await api("sources")).sources
  const { icon } = await api("sources/" + source.id + "/icon")
  const checkIcon = async (scope) => {
    const image = scope.locator('img[src="' + icon + '"]').first()
    await image.waitFor()
    assert.ok(await image.evaluate((node) => node.complete && node.naturalWidth > 0))
  }
  await page.setViewportSize(viewport)
  if (target === "web") await page.goto(origin)
  const login = page.locator("input[type=password]")
  await login.fill(token)
  await login.press("Enter")
  const feed = await articleFeed(page, source)
  await checkIcon(feed)
  await feed.click()
  const title = page.getByText("推理代码示例", { exact: true }).first()
  await checkIcon(page.locator("[data-entry-id]").filter({ has: title }))
  await title.click()
  await checkIcon(page.getByTestId("entry-render"))
  if (target === "web") {
    assert.equal(iconRequests, 1)
    const iconUrl = origin + "/api/v1/sources/" + source.id + "/icon"
    await page.route(iconUrl, (route) =>
      route.fulfill({ json: { icon: "data:image/png;base64,AAAA" } }),
    )
    await Promise.all([page.waitForResponse(iconUrl), page.reload()])
    const fallback = await articleFeed(page, source)
    await fallback.getByText(source.title[0], { exact: true }).waitFor()
    assert.equal(await fallback.locator("img").count(), 0)
  }
  assert.deepEqual(external, [])
  console.log(target, "PASS sidebar, list and article icons")
}
