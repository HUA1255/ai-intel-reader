import { createServer } from "node:http"
import { readFile } from "node:fs/promises"
import { resolve, sep } from "node:path"
import { createRequire } from "node:module"
import { once } from "node:events"

const mime = createRequire(new URL("../../client/package.json", import.meta.url))("mime-types")
const date = "2026-12-20T03:00:00.000Z"
const user = {
  id: "310000000000000001",
  name: "本地读者",
  handle: "reader",
  email: "reader@example.invalid",
  emailVerified: true,
  createdAt: date,
  updatedAt: date,
}
const feeds = {
  id: "310000000000000002",
  type: "feed",
  title: "工程笔记",
  url: "https://example.invalid/atom.xml",
  siteUrl: "https://example.invalid",
}
const subscription = {
  userId: user.id,
  view: 0,
  category: "AI 研究",
  createdAt: date,
  feedId: feeds.id,
  feeds,
  isPrivate: false,
  hideFromTimeline: false,
}

const entries = [
  {
    title: "推理服务的首字延迟",
    description: "分开观察排队、预填充和解码的时间。",
    content:
      "<p>记录首个 token 的返回时间。</p><p>在同一组提示词上，依次测量排队、预填充和解码的耗时。将结果按输入长度分组，可以区分长上下文与突发流量带来的延迟。</p><h2>如何记录</h2><pre><code>latency_ms = (first_token - start) * 1000</code></pre><p>固定模型和硬件，在每次测试后记录中位数和第 95 百分位数。</p><table><thead><tr><th>样本</th><th>输入长度</th></tr></thead><tbody><tr><td>A</td><td>512 tokens</td></tr><tr><td>B</td><td>4096 tokens</td></tr></tbody></table>",
  },
  {
    title: "HBM 带宽与批处理",
    description: "对比两种批处理策略的显存开销。",
    content: "<p>先固定序列长度，再调整 batch size。</p>",
  },
].map((entry, index) => ({
  feeds,
  entries: {
    ...entry,
    id: "31000000000000001" + index,
    guid: "atom-" + index,
    author: "工程组",
    url: "https://example.invalid/article/" + index,
    insertedAt: date,
    publishedAt: index ? "2026-12-19T01:00:00.000Z" : date,
    language: "zh-CN",
  },
  read: false,
}))

export async function startFixture(webRoot) {
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, "http://127.0.0.1:38537")
    const path = url.pathname.replace(/\/$/, "")
    if (path.includes("\\")) return res.writeHead(400).end()
    const file = resolve(
      webRoot,
      "." +
        (!path || path.startsWith("/timeline/") || path.startsWith("/settings/")
          ? "/index.html"
          : path),
    )
    if (file.startsWith(resolve(webRoot) + sep)) {
      const body = await readFile(file).catch(() => null)
      if (body) {
        res.setHeader(
          "Content-Type",
          mime.contentType(mime.lookup(file) || "application/octet-stream") ||
            "application/octet-stream",
        )
        return res.end(body)
      }
    }

    res.setHeader("Content-Type", "application/json; charset=utf-8")
    const ok = (data) => res.end(JSON.stringify({ code: 0, data }))
    if (path.startsWith("/entries/read-histories/"))
      return ok({ users: {}, total: 0, entryReadHistories: null })
    switch (path) {
      case "/better-auth/get-session":
        return res.end(
          JSON.stringify({ user, session: { userId: user.id, expiresAt: "2030-01-01T00:00:00Z" } }),
        )
      case "/subscriptions":
        return ok([subscription])
      case "/reads":
        return ok([{ id: feeds.id, count: 2 }])
      case "/entries": {
        if (req.method === "GET")
          return ok(entries.find((item) => item.entries.id === url.searchParams.get("id")))
        let body = ""
        for await (const chunk of req) body += chunk
        const { publishedAfter, publishedBefore } = JSON.parse(body || "{}")
        return ok(publishedAfter || publishedBefore ? [] : entries)
      }
      case "/billing/status":
        return ok({
          trialEligible: false,
          trialDays: null,
          freeTierGraceEndsAt: null,
          yearlySwitch: null,
          unpaidRenewal: null,
        })
      case "/ai/summary":
        return ok(null)
      case "/entries/stream":
        return res.end(entries.map((item) => JSON.stringify(item.entries)).join("\n") + "\n")
      case "/feeds":
        return ok({ feed: feeds })
      case "/settings":
        return res.end(JSON.stringify({ code: 0, settings: {}, updated: {} }))
      case "/status/configs":
        return ok({})
      default:
        res.statusCode = 404
        return res.end("{}")
    }
  })
  server.listen(38537, "127.0.0.1")
  await once(server, "listening")
  return server
}
