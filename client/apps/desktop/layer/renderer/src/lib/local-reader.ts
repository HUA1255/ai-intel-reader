import { FeedViewType } from "@follow/constants"
import { IN_ELECTRON } from "@follow/shared/constants"

import { FEED_FEATURED, FEED_LATER, FEED_READ, topicId } from "~/constants/app"

import { ipcServices } from "./client"
import { queryClient } from "./query-client"

const storageKey = "reader-session"
export const sessionExpired = "reader-session-expired"

// Credentials are scoped to this tab or to the running Electron main process.
export async function readerFetch(path: string, options: RequestInit = {}, token?: string) {
  if (!path.startsWith("/api/v1/")) throw new Error("Invalid reader path")
  const headers = new Headers(options.headers)
  const method = options.method ?? "GET"
  let response: Response
  if (IN_ELECTRON) {
    if (options.body && typeof options.body !== "string") throw new Error("Expected text")
    const result = await ipcServices!.auth.readerRequest({
      path,
      token,
      method,
      contentType: headers.get("content-type") ?? undefined,
      body: typeof options.body === "string" ? options.body : undefined,
    })
    response = new Response(result.status === 204 ? null : result.body, {
      status: result.status,
      headers: result.headers,
    })
  } else {
    const url = new URL(path, window.location.origin)
    if (url.origin !== window.location.origin || !url.pathname.startsWith("/api/v1/")) {
      throw new Error("Invalid reader origin")
    }
    headers.set("Authorization", `Bearer ${token ?? sessionStorage.getItem(storageKey) ?? ""}`)
    response = await fetch(url, {
      ...options,
      headers,
      redirect: "error",
      credentials: "omit",
      cache: "no-store",
    })
    if (response.ok && token && path === "/api/v1/me") sessionStorage.setItem(storageKey, token)
    if (response.status === 401) sessionStorage.removeItem(storageKey)
  }
  if (response.status === 401) window.dispatchEvent(new Event(sessionExpired))
  return response
}

type Source = {
  id: string
  title: string
  category: string
  view: FeedViewType
  url: string
  site_url: string
  unread: number
  checked_at: string | null
  paused: boolean
  error: string | null
}
export type Alternative = { id: string; title: string; source: string; url: string }
export const alternativesKey = (id: string) => ["reader-alternatives", id] as const
type Item = {
  alternatives?: Alternative[]
  id: string
  source: string
  title: string
  author: string
  url: string
  discovered_at: string
  published_at: string | null
  read: boolean
  starred: boolean
  later: boolean
  position: number
  images?: string[]
  content?: string
  summary?: string
  publisher?: string
  revision?: number
  content_status: "pending" | "ready" | "restricted" | "failed"
  content_error?: string
  retry_at?: string | null
}

export type ArticleState = Pick<
  Item,
  "content_status" | "content_error" | "retry_at" | "url" | "revision"
> & {
  canFetch: boolean
  hasSummary: boolean
}

export const positionKey = (id: string) => ["reader-position", id] as const

export const articleKey = (id: string) => ["reader-article", id] as const
export const briefKey = (id: string) => ["reader-brief", id] as const

export async function fetchArticle(id: string) {
  const previous = queryClient.getQueryData<ArticleState>(articleKey(id))
  const response = await readerFetch(`/api/v1/items/${encodeURIComponent(id)}/fetch-content`, {
    method: "POST",
  })
  await queryClient.refetchQueries({ queryKey: ["entry", id], exact: true })
  if (!response.ok) throw new Error((await response.json()).detail)
  const updated = queryClient.getQueryData<ArticleState>(articleKey(id))
  if (updated?.revision !== previous?.revision) {
    await queryClient.resetQueries({ queryKey: briefKey(id), exact: true })
  }
}

async function json<T>(path: string, changes?: Record<string, boolean>): Promise<T> {
  const response = await readerFetch(
    `/api/v1/${path}`,
    changes
      ? {
          method: "PATCH",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(changes),
        }
      : {},
  )
  if (!response.ok) throw response
  return response.json()
}

export async function readLaterState(entryId: string, later?: boolean) {
  const item =
    later === undefined
      ? await json<Item>(`items/${encodeURIComponent(entryId)}`)
      : await json<Item>(`me/items/${encodeURIComponent(entryId)}`, { later })
  if (
    item.id !== entryId ||
    typeof item.later !== "boolean" ||
    (later !== undefined && later !== item.later)
  ) {
    throw new Error("Unexpected read-later response")
  }
  return item.later
}

let loading: Promise<{ sources: Source[] }> | undefined
export async function getSources() {
  loading ??= json<{ sources: Source[] }>("sources").finally(() => {
    loading = undefined
  })
  return (await loading).sources
}

export async function getSourceIcon(id: string) {
  const { icon } = await json<{ icon: string | null }>(`sources/${encodeURIComponent(id)}/icon`)
  return icon && /^data:image\/(?:png|jpeg|gif|webp|avif|x-icon);base64,/.test(icon) ? icon : null
}

export async function saveSubscriptionView(id: string, view: FeedViewType) {
  const response = await readerFetch("/api/v1/me/settings", {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ subscription_views: { [id]: view } }),
  })
  if (!response.ok) throw response
  loading = undefined
  await queryClient.resetQueries({ queryKey: ["entries"] })
}

export function searchItems(query: string, cursor: string | null) {
  const params = new URLSearchParams(query)
  if (cursor) params.set("cursor", cursor)
  return json<{ items: Item[]; next_cursor: string | null }>(`items?${params}`)
}

function feed(source?: Source) {
  if (!source) throw Response.json({ code: 404 }, { status: 404 })
  return {
    type: "feed",
    id: source.id,
    title: source.title,
    url: source.url,
    siteUrl: source.site_url,
  }
}

function entry(item: Item, sources: Source[]) {
  const source = sources.find((s) => s.id === item.source)
  return {
    entries: {
      ...item,
      guid: item.id,
      media: item.images?.map((url) => ({ type: "photo", url })) ?? [],
      insertedAt: item.discovered_at,
      publishedAt: item.published_at,
    },
    feeds: feed(source),
    // Folo stores publishedAt as a non-null Date, converting null to the epoch.
    // Keep the original absence separate from the sort value and real epoch dates.
    settings: { publicationDateMissing: item.published_at === null },
    read: item.read,
    view: source?.view,
    from: ["feed"],
    ...(item.starred && { collections: { createdAt: item.discovered_at } }),
  }
}

const ok = (data?: unknown) => Response.json({ code: 0, data })

async function list(request: Request) {
  const { feedId, feedIdList, publishedBefore, publishedAfter, isCollection, read, limit, view } =
    await request.json()
  const params = new URLSearchParams({ limit: String(limit ?? 50) })
  if (typeof view === "number" && view !== FeedViewType.All)
    params.set("timeline_view", String(view))
  const topic = topicId(feedId)
  if (feedId === FEED_FEATURED) {
    params.set("view", "featured")
    params.set("timezone", Intl.DateTimeFormat().resolvedOptions().timeZone)
  } else if (feedId === FEED_LATER || feedId === FEED_READ) params.set("state", feedId)
  else if (topic) params.set("topic_id", topic)
  else if (isCollection) params.set("state", "starred")
  else if (feedId && feedId !== "all") params.set("source", feedId)
  else params.set("view", "all")
  const sources = await getSources()
  let cursor: string | null = publishedBefore ?? publishedAfter
  do {
    if (cursor) params.set("cursor", cursor)
    const page = await json<{ items: Item[]; next_cursor: string | null }>(`items?${params}`)
    if (feedId === FEED_FEATURED) {
      for (const item of page.items) {
        queryClient.setQueryData(
          alternativesKey(item.id),
          (item.alternatives ?? []).map((other) => ({
            ...other,
            source: sources.find((s) => s.id === other.source)?.title ?? other.source,
          })),
        )
      }
    }
    const data = page.items
      .filter(
        (item) =>
          (!feedIdList || feedIdList.includes(item.source)) &&
          (!isCollection || item.starred) &&
          (read === undefined || item.read === read),
      )
      .map((item) => entry(item, sources))
    cursor = page.next_cursor
    if (data.length || !cursor) return Response.json({ code: 0, data, next_cursor: cursor })
  } while (cursor)
  return ok([])
}

async function writeReads(ids: string[], read: boolean) {
  if (!ids.length) return
  const response = await readerFetch("/api/v1/me/reads", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ entry_ids: ids, read }),
  })
  if (!response.ok) throw response
}

async function markAllRead(request: Request) {
  const { feedId, feedIdList, view, listId, inboxId, startTime, endTime, insertedBefore } =
    await request.json()
  if (listId || inboxId) return Response.json({ code: 422 }, { status: 422 })
  const sources: string[] =
    feedIdList ??
    (feedId
      ? [feedId]
      : (await getSources())
          .filter((s) => view == null || view === FeedViewType.All || s.view === view)
          .map((s) => s.id))
  const read: Record<string, number> = {}
  const ids: string[] = []
  for (const source of new Set(sources)) {
    if (!/^[1-9]\d*$/.test(source)) return Response.json({ code: 422 }, { status: 422 })
    const query = new URLSearchParams({ source, state: "unread", limit: "100" })
    let cursor: string | null = null
    do {
      const page = await searchItems(query.toString(), cursor)
      for (const item of page.items) {
        const published = item.published_at ? Date.parse(item.published_at) : 0
        if (
          published < startTime ||
          published > endTime ||
          Date.parse(item.discovered_at) >= insertedBefore
        )
          continue
        ids.push(item.id)
        read[source] = (read[source] ?? 0) + 1
      }
      cursor = page.next_cursor
    } while (cursor)
  }
  await writeReads(ids, true)
  return ok({ read })
}

async function write(request: Request, field: "read" | "starred") {
  const { entryId, entryIds } = await request.json()
  const value = request.method === "POST"
  if (field === "read" && entryIds?.length > 1) {
    await writeReads(entryIds, value)
    return ok()
  }
  for (const id of entryIds ?? [entryId]) {
    if (!/^[1-9]\d*$/.test(id)) return Response.json({ code: 422 }, { status: 422 })
    const updated = await json<Item>(`me/items/${id}`, { [field]: value })
    if (updated.id !== id || updated[field] !== value) {
      return Response.json({ code: 409 }, { status: 409 })
    }
  }
  return ok()
}

// Translate the SDK's routes only here. Unknown calls never leave the client.
export const localFoloFetch: typeof fetch = async (input, options) => {
  const request = new Request(input, options)
  const url = new URL(request.url)
  const id = url.searchParams.get("id")
  const route = `${request.method} ${url.pathname.replace(/\/$/, "")}`
  try {
    switch (route) {
      case "GET /better-auth/get-session": {
        const user = await json<{ id: string }>("me")
        return Response.json({
          code: 0,
          user: { ...user, emailVerified: true },
          session: { userId: user.id },
        })
      }
      case "PATCH /subscriptions": {
        const body = await request.json()
        if (
          Object.keys(body).some((key) => key !== "feedId" && key !== "view") ||
          !body.feedId ||
          typeof body.view !== "number"
        ) {
          return Response.json({ code: 422 }, { status: 422 })
        }
        await saveSubscriptionView(body.feedId, body.view)
        return ok()
      }
      case "GET /subscriptions":
        return ok(
          (await getSources()).map((source) => ({
            feedId: source.id,
            userId: "1",
            category: source.category,
            title: source.title,
            view: source.view,
            isPrivate: false,
            hideFromTimeline: false,
            feeds: feed(source),
          })),
        )
      case "GET /reads":
        return ok(
          Object.fromEntries((await getSources()).map((source) => [source.id, source.unread])),
        )
      case "GET /feeds":
        return ok({ feed: feed((await getSources()).find((source) => source.id === id)) })
      case "POST /entries":
        return await list(request)
      case "GET /entries": {
        const item = await json<Item>(`items/${encodeURIComponent(id ?? "")}`)
        queryClient.setQueryData(positionKey(item.id), item.position)
        const { url, content_status, content_error, retry_at } = item
        queryClient.setQueryData<ArticleState>(articleKey(item.id), {
          revision: item.revision,
          canFetch: Boolean(item.publisher),
          hasSummary: Boolean(item.summary),
          url,
          content_status,
          content_error,
          retry_at,
        })
        item.content ||= item.summary
        return ok(entry(item, await getSources()))
      }
      case "POST /reads/all":
        return await markAllRead(request)
      case "POST /reads":
      case "DELETE /reads":
        return await write(request, "read")
      case "POST /collections":
      case "DELETE /collections":
        return await write(request, "starred")
      default:
        return Response.json({ code: 404 }, { status: 404 })
    }
  } catch (error) {
    if (error instanceof Response) return error
    throw error
  }
}
