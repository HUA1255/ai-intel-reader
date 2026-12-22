// SwipeWrapper mounts the Articles sidebar before the All sidebar finishes exiting.
// Wait for the target header first so a lone outgoing sidebar cannot satisfy the count.
export async function articleFeed(page, source) {
  const sidebar = page.locator("#feeds-area")
  await page.locator("section").filter({ has: sidebar }).getByText("文章", { exact: true }).waitFor()
  await page.waitForFunction(() => document.querySelectorAll("#feeds-area").length === 1)
  const category = sidebar.getByRole("button", { name: source.category, exact: true })
  await category.waitFor()
  if ((await category.getAttribute("aria-expanded")) !== "true") await category.click()
  const feed = sidebar.locator('[data-sub="feed-' + source.id + '"]')
  await feed.waitFor()
  return feed
}
