// This entry point is never packaged. The synthetic host is mapped only in the test process.
const { app } = require("electron")
const { join } = require("node:path")
app.setPath("userData", process.env.READER_TEST_PROFILE)
const { launch } = require("../../macos/application.cjs")
let offline = process.env.OFFLINE_ONCE === "1"
let revoked = false
let attempts = 0
app.on("test-expired", () => {
  revoked = true
})
app.on("test-offline", () => {
  offline = true
})
const port = process.env.READER_TEST_PORT
const send = async (url, options) => {
  const { origin, pathname, search } = new URL(url)
  if (origin !== "https://demo.invalid") throw Error("unknown host")
  if (offline && pathname === "/api/v1/me") {
    offline = false
    return new Response(null, { status: 503 })
  }
  if (revoked) return new Response(null, { status: 401 })
  if (port) return fetch("http://127.0.0.1:" + Number(port) + pathname + search, options)
  if (options.headers.authorization !== "Bearer sample-reader-only")
    return new Response(null, { status: 401 })
  if (pathname === "/api/v1/ai") return Response.json({ enabled: true })
  if (pathname === "/api/v1/items/3/ai") {
    const failure = ["article_fetch", "provider_auth", "timeout", "invalid_result", "daily_limit"][
      attempts++
    ]
    if (failure) {
      const status =
        failure === "daily_limit"
          ? 429
          : failure === "timeout" || failure === "article_fetch"
            ? 504
            : 502
      return new Response(null, {
        status,
        headers: { "X-Reader-Error": failure, ...(status === 429 ? { "Retry-After": "30" } : {}) },
      })
    }
    return Response.json({
      task: "brief",
      cached: false,
      result: { summary: "重试成功", points: ["甲", "乙", "丙"], tags: ["测试"] },
    })
  }
  if (pathname === "/api/v1/me")
    return Response.json({ id: "1", handle: "reader", name: "测试读者", settings: {} })
  if (pathname === "/api/v1/sources")
    return Response.json({
      sources: [
        { id: "2", title: "示例", unread: 1, category: "RSS", url: "https://example.invalid/" },
      ],
    })
  if (pathname.startsWith("/api/v1/items")) {
    const item = {
      id: "3",
      source: "2",
      title: "离线测试",
      url: "https://example.invalid/test",
      published_at: new Date().toISOString(),
      content: "<p>Example</p>",
      read: false,
      starred: false,
      later: false,
      position: 0,
      content_status: "ready",
      summary: "Example",
    }
    return Response.json(pathname.endsWith("/items") ? { items: [item] } : item)
  }
  return Response.json({
    enabled: false,
    items: [],
    topics: [],
    sources: [],
    deleted: [],
    settings: {},
  })
}
launch({ web: join(process.env.READER_TEST_CLIENT, "apps/desktop/out/web"), send })
