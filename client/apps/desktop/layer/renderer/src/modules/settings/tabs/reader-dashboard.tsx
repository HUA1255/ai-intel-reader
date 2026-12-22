import { Button } from "@follow/components/ui/button/index.js"
import { Input } from "@follow/components/ui/input/index.js"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@follow/components/ui/tabs/index.js"
import { useInfiniteQuery, useQuery } from "@tanstack/react-query"
import type { FormEvent } from "react"
import { useState } from "react"
import { useTranslation } from "react-i18next"

import { getSources, readerFetch } from "~/lib/local-reader"
import { useTopics } from "~/lib/topics"

type Channel = {
  source: string
  status: string
  last_success_at: string | null
  error: string | null
}

type Observation = {
  id: number
  source: string
  company: string
  period_start: string
  period_end: string
  value: string | null
  currency: string | null
  unit: string
  basis: string
  revision: number
  published_at: string | null
  discovered_at: string
  url: string
  details: {
    accession?: string
    form?: string
    generated_on?: string
    report_url?: string
    scope?: string
  }
}

type Page<T> = { items: T[]; next_cursor: string | null; sources?: Channel[] }

const field = "h-8 min-w-0 truncate rounded-md bg-fill-tertiary px-2 text-sm text-text"
const form = "grid grid-cols-[repeat(auto-fit,minmax(min(100%,8rem),1fr))] items-end gap-2"

function useRecords<T>(path: string) {
  const [query, setQuery] = useState("")
  const result = useInfiniteQuery({
    queryKey: ["reader-dashboard", path, query],
    initialPageParam: null as string | null,
    queryFn: async ({ pageParam, signal }): Promise<Page<T>> => {
      const params = new URLSearchParams(query)
      if (pageParam) params.set("cursor", pageParam)
      const response = await readerFetch(`/api/v1/${path}?${params}`, { signal })
      if (!response.ok) throw response
      return response.json()
    },
    getNextPageParam: (page) => page.next_cursor,
    retry: false,
    staleTime: 0,
    gcTime: 0,
  })
  const apply = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const params = new URLSearchParams()
    for (const [key, value] of new FormData(event.currentTarget)) {
      if (typeof value === "string" && value.trim()) params.set(key, value.trim())
    }
    if (params.toString() === query) void result.refetch()
    else setQuery(params.toString())
  }
  return {
    apply,
    params: new URLSearchParams(query),
    items: result.data?.pages.flatMap((page) => page.items) ?? [],
    channels: result.data?.pages[0]?.sources ?? [],
    loading: result.isFetching,
    failed: result.isError,
    more: result.hasNextPage,
    load: () => (result.hasNextPage ? result.fetchNextPage() : result.refetch()),
  }
}

function Results({ records }: { records: ReturnType<typeof useRecords> }) {
  const { t } = useTranslation("settings")
  return (
    <div className="space-y-2 text-text-secondary" role="status">
      {records.failed && <p className="text-red">{t("dashboard.error")}</p>}
      {!records.loading && !records.failed && !records.items.length && (
        <p>{t("dashboard.empty")}</p>
      )}
      {(records.failed || records.more || records.loading) && (
        <Button
          size="sm"
          variant="outline"
          isLoading={records.loading}
          onClick={() => void records.load()}
        >
          {records.more ? t("dashboard.more") : t("sources.sync")}
        </Button>
      )}
    </div>
  )
}

function SourceStatus({ channels }: { channels: Channel[] }) {
  const { t } = useTranslation("settings")
  return (
    <details className="rounded-lg bg-fill-quaternary px-3 py-2 text-text-secondary">
      <summary className="cursor-pointer">{t("dashboard.status")}</summary>
      {channels.map((channel) => (
        <p key={channel.source} className="mt-2 text-xs">
          <strong>{channel.source.toUpperCase()}</strong>{" "}
          {channel.status === "disabled" && t("discovery.disabled")}
          {channel.status === "pending" && t("dashboard.pending")}
          {channel.status === "running" && t("sources.refreshing")}
          {channel.error && <span className="text-orange">{channel.error}</span>}
          {channel.last_success_at && (
            <>
              {" "}
              · {t("discovery.success")} {new Date(channel.last_success_at).toLocaleString()}
            </>
          )}
        </p>
      ))}
    </details>
  )
}

function RecordRow({ item }: { item: Observation }) {
  const { t } = useTranslation("settings")
  const { details, currency, unit, url } = item
  return (
    <article className="space-y-1.5 py-4 tabular-nums">
      <div className="flex flex-wrap items-baseline justify-between gap-x-2">
        <h3 className="font-medium">
          {details.scope !== "industry" && <>{item.company} · </>}
          {item.basis}
        </h3>
        <strong className="select-text text-base">
          {[item.value ?? t("dashboard.missing"), unit, currency !== unit && currency]
            .filter(Boolean)
            .join(" ")}
        </strong>
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-text-secondary">
        <span>
          {item.period_start} – {item.period_end}
        </span>
        <span>
          {t("dashboard.published")} {item.published_at ?? t("dashboard.unknown")}
        </span>
        {details.generated_on && (
          <span>
            {t("dashboard.generated")} {details.generated_on}
          </span>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-text-secondary">
        <span className="rounded bg-fill-tertiary px-1.5 py-0.5 text-text">
          {t("dashboard.revision", { version: item.revision })}
        </span>
        <span>
          {item.source.toUpperCase()} {details.form} {details.accession}
        </span>
        <span>
          {t("dashboard.saved")} {new Date(item.discovered_at).toLocaleString()}
        </span>
        <a
          className="text-blue hover:underline"
          href={url}
          target="_blank"
          rel="noopener noreferrer"
        >
          {t("dashboard.evidence")} ↗
        </a>
        {details.report_url && details.report_url !== url && (
          <a
            className="text-blue hover:underline"
            href={details.report_url}
            target="_blank"
            rel="noopener noreferrer"
          >
            {t("dashboard.report")} ↗
          </a>
        )}
      </div>
    </article>
  )
}

function Metrics() {
  const { t } = useTranslation("settings")
  const records = useRecords<Observation>("observations")
  const [selected, setSelected] = useState("")
  const channels = records.channels.filter(({ source }) => source !== "gdelt")
  return (
    <div className="space-y-3">
      <form className={form} onSubmit={records.apply}>
        <select
          className={field}
          name="source"
          value={selected}
          onChange={(event) => setSelected(event.target.value)}
          aria-label={t("dashboard.source")}
        >
          <option value="">{t("dashboard.all")}</option>
          {selected && !channels.length && (
            <option value={selected}>{selected.toUpperCase()}</option>
          )}
          {channels.map(({ source }) => (
            <option key={source} value={source}>
              {source.toUpperCase()}
            </option>
          ))}
        </select>
        <select className={field} name="metric" aria-label={t("dashboard.metric")}>
          <option value="">{t("dashboard.metric")}</option>
          <option value="revenue">{t("dashboard.revenue")}</option>
          <option value="trade_value">{t("dashboard.trade")}</option>
        </select>
        <Input
          name="period"
          aria-label={t("dashboard.period")}
          placeholder={t("dashboard.period_hint")}
          pattern="[0-9]{4}(-(0[1-9]|1[0-2]))?"
          maxLength={7}
        />
        <Button type="submit">{t("dashboard.apply")}</Button>
      </form>
      <p className="text-xs text-text-secondary">{t("dashboard.history")}</p>
      <div className="divide-y divide-border">
        {records.items.map((item) => (
          <RecordRow key={item.id} item={item} />
        ))}
      </div>
      <Results records={records} />
      <SourceStatus channels={channels} />
    </div>
  )
}

type Story = { id: number; title: string; url: string; seen_at: string }

function News() {
  const { t } = useTranslation("settings")
  const records = useRecords<Story>("company-news")
  return (
    <div className="space-y-3">
      <form className={form} onSubmit={records.apply}>
        <Input type="month" name="period" aria-label={t("dashboard.month")} />
        <Button type="submit">{t("dashboard.apply")}</Button>
      </form>
      <p className="text-xs text-text-secondary">{t("dashboard.news_hint")}</p>
      <ul className="divide-y divide-border">
        {records.items.map((item) => (
          <li className="space-y-1 py-3" key={item.id}>
            <a
              className="font-medium text-blue hover:underline"
              href={item.url}
              target="_blank"
              rel="noopener noreferrer"
            >
              {item.title}
            </a>
            <p className="text-xs text-text-secondary">
              GDELT · {new Date(item.seen_at).toISOString().slice(0, 16).replace("T", " ")} UTC
            </p>
          </li>
        ))}
      </ul>
      <Results records={records} />
      <SourceStatus channels={records.channels} />
    </div>
  )
}

type Entry = {
  id: string
  source: string
  title: string
  topics?: string[]
  published_at: string | null
}

function Coverage() {
  const { t } = useTranslation("settings")
  const { t: app } = useTranslation()
  const records = useRecords<Entry>("items")
  const sources = useQuery({
    queryKey: ["reader-search-sources"],
    queryFn: getSources,
    staleTime: 0,
    retry: false,
  })
  const topics = useTopics()
  const sourceId = records.params.get("source")
  const visible = sources.data?.filter(({ id }) => !sourceId || sourceId === id) ?? []
  const grouped = new Map<string, Entry[]>()
  const tags = new Map<string, number>()
  for (const entry of records.items) {
    const group = grouped.get(entry.source) ?? []
    group.push(entry)
    grouped.set(entry.source, group)
    for (const tag of entry.topics?.length ? entry.topics : [t("dashboard.untagged")]) {
      tags.set(tag, (tags.get(tag) ?? 0) + 1)
    }
  }
  return (
    <div className="space-y-4">
      <form className={form} onSubmit={records.apply}>
        <input
          type="hidden"
          name="timezone"
          value={Intl.DateTimeFormat().resolvedOptions().timeZone}
        />
        <select className={field} name="source" aria-label={app("search.source")}>
          <option value="">{t("dashboard.all")}</option>
          {sources.data?.map(({ id, title }) => (
            <option key={id} value={id}>
              {title}
            </option>
          ))}
        </select>
        <select className={field} name="topic_id" aria-label={t("dashboard.topic")}>
          <option value="">{t("dashboard.topic")}</option>
          {topics.data?.topics.map(({ id, name }) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
        <Input
          name="topic"
          maxLength={80}
          aria-label={app("search.topic")}
          placeholder={app("search.topic")}
        />
        <label className="min-w-0 text-xs text-text-secondary">
          {app("search.since")}
          <input className={`${field} w-full`} type="date" name="since" />
        </label>
        <label className="min-w-0 text-xs text-text-secondary">
          {app("search.until")}
          <input className={`${field} w-full`} type="date" name="until" />
        </label>
        <Button type="submit">{t("dashboard.apply")}</Button>
      </form>
      {(sources.isError || topics.isError) && (
        <Button
          variant="outline"
          onClick={() => {
            if (sources.isError) void sources.refetch()
            if (topics.isError) void topics.refetch()
          }}
        >
          {t("dashboard.error")}
        </Button>
      )}
      {sources.data && !records.failed && !records.loading && (
        <h3 className="font-semibold">
          {t("dashboard.summary", {
            total: records.items.length,
            seen: grouped.size,
            sources: visible.length,
          })}
        </h3>
      )}
      <p className="text-xs text-text-secondary">{t("dashboard.dates")}</p>
      {!!tags.size && (
        <div className="flex flex-wrap items-baseline gap-2">
          <h3 className="font-medium">{t("dashboard.distribution")}</h3>
          {[...tags]
            .sort((a, b) => b[1] - a[1])
            .map(([tag, count]) => (
              <span key={tag} className="rounded-md bg-fill-tertiary px-2 py-1 text-xs">
                {tag} · {count}
              </span>
            ))}
        </div>
      )}
      <Results records={records} />
      {!records.failed &&
        !records.loading &&
        visible.map((source) => {
          const entries = grouped.get(source.id) ?? []
          return (
            <div key={source.id} className="space-y-2 border-t border-border pt-3">
              <div className="flex flex-wrap items-baseline justify-between gap-1">
                <strong>
                  {source.title} · {entries.length}
                </strong>
                <span className="text-xs text-text-secondary">
                  {t("sources.checked")}{" "}
                  {source.checked_at
                    ? new Date(source.checked_at).toLocaleString()
                    : t("dashboard.unknown")}
                </span>
              </div>
              {source.paused && <span className="text-text-secondary">{t("sources.paused")}</span>}
              {source.error && <p className="text-orange">{source.error}</p>}
              {entries.map((entry) => (
                <div
                  key={entry.id}
                  className="flex flex-wrap items-baseline justify-between gap-x-2"
                >
                  <span>{entry.title}</span>
                  <time className="text-xs text-text-secondary">
                    {entry.published_at
                      ? new Date(entry.published_at).toLocaleDateString()
                      : t("dashboard.unknown")}
                  </time>
                </div>
              ))}
            </div>
          )
        })}
    </div>
  )
}

export function ReaderDashboard() {
  const { t } = useTranslation("settings")
  return (
    <section data-testid="reader-dashboard" className="text-sm text-text [overflow-wrap:anywhere]">
      <Tabs defaultValue="metrics" className="space-y-4">
        <TabsList className="grid w-full grid-cols-3 border-b border-border">
          {(["metrics", "news", "coverage"] as const).map((name) => (
            <TabsTrigger
              key={name}
              value={name}
              className="min-w-0 whitespace-normal px-0 max-sm:text-xs"
            >
              {t(`dashboard.${name}`)}
            </TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value="metrics">
          <Metrics />
        </TabsContent>
        <TabsContent value="news">
          <News />
        </TabsContent>
        <TabsContent value="coverage">
          <Coverage />
        </TabsContent>
      </Tabs>
    </section>
  )
}
