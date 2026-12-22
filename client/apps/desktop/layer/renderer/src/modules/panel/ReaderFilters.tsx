import { useInfiniteQuery, useQuery } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"

import { getSources, searchItems } from "~/lib/local-reader"
import { useSearchType } from "~/store/search"
import { SearchType } from "~/store/search/constants"

const defaults = {
  source: "",
  publisher: "",
  section: "",
  state: "",
  topic: "",
  since: "",
  until: "",
}

export function useReaderSearch(open: boolean) {
  const [filters, setFilters] = useState(defaults)
  const [keyword, setKeyword] = useState("")
  const type = useSearchType()
  const sources = useQuery({
    queryKey: ["reader-search-sources"],
    queryFn: getSources,
    enabled: open,
    staleTime: 0,
    retry: false,
  })
  const params = new URLSearchParams({
    view: "all",
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  })
  for (const [key, value] of Object.entries({ ...filters, q: keyword })) {
    if (value.trim()) params.set(key, value.trim())
  }
  const query = params.toString()
  const [submitted, setSubmitted] = useState(query)
  useEffect(() => {
    const timer = setTimeout(() => setSubmitted(query), 250)
    return () => clearTimeout(timer)
  }, [query])
  const pending = query !== submitted
  const entries = useInfiniteQuery({
    queryKey: ["reader-search", submitted],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => searchItems(submitted, pageParam),
    getNextPageParam: (page) => page.next_cursor,
    enabled: open && !pending && !!(type & SearchType.Entry),
    staleTime: 0,
    gcTime: 0,
    retry: false,
  })
  const articles = !!(type & SearchType.Entry)
  const feeds =
    type & SearchType.Feed && keyword.trim() && (!articles || !Object.values(filters).some(Boolean))
      ? sources.data?.filter(({ title, url }) =>
          `${title} ${url}`.toLowerCase().includes(keyword.trim().toLowerCase()),
        )
      : []
  return {
    filters,
    setFilters,
    sources: sources.data ?? [],
    keyword,
    setKeyword,
    articles,
    feeds: (feeds ?? []).map((source) => ({
      item: { ...source, type: "feed", siteUrl: source.site_url },
    })),
    entries:
      articles && !pending
        ? (entries.data?.pages.flatMap((page) =>
            page.items.map((item) => ({ item, feedId: item.source })),
          ) ?? [])
        : [],
    loading: pending || sources.isFetching || (articles && entries.isFetching),
    failed: sources.isError || (articles && entries.isError),
    retry: () => {
      if (sources.isError) void sources.refetch()
      if (articles) void entries.refetch()
    },
    more: articles && entries.hasNextPage && !pending,
    load: entries.fetchNextPage,
  }
}

const field = "min-w-0 truncate rounded-md bg-fill-tertiary px-2 py-1.5 text-text"

export function ReaderFilters({ search }: { search: ReturnType<typeof useReaderSearch> }) {
  const { t } = useTranslation()
  const { filters, setFilters, sources } = search
  const bind = (key: keyof typeof filters) => ({
    value: filters[key],
    onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
      const { value } = event.target
      setFilters({ ...filters, [key]: value })
    },
  })
  return (
    <div
      className="grid max-h-[30vh] shrink-0 grid-cols-2 gap-2 overflow-auto border-b border-border px-5 py-3 text-xs sm:grid-cols-4"
      onKeyDown={(e) => {
        if (e.key !== "Escape") e.stopPropagation()
      }}
    >
      <select className={field} aria-label={t("search.source")} {...bind("source")}>
        <option value="">{t("search.source")}</option>
        {sources.map(({ id, title }) => (
          <option key={id} value={id}>
            {title}
          </option>
        ))}
      </select>
      <select className={field} aria-label={t("search.publisher")} {...bind("publisher")}>
        <option value="">{t("search.publisher")}</option>
        <option value="openai">OpenAI</option>
        <option value="anthropic">Anthropic</option>
      </select>
      <select className={field} aria-label={t("search.section")} {...bind("section")}>
        <option value="">{t("search.section")}</option>
        <option value="engineering">{t("search.engineering")}</option>
        <option value="research">{t("search.research")}</option>
        <option value="news">{t("search.news")}</option>
        <option value="alignment">Alignment</option>
      </select>
      <select className={field} aria-label={t("search.state")} {...bind("state")}>
        <option value="">{t("search.state")}</option>
        <option value="unread">{t("search.unread")}</option>
        <option value="read">{t("reader.read")}</option>
        <option value="starred">{t("words.starred")}</option>
        <option value="later">{t("reader.later")}</option>
      </select>
      <input
        className={field}
        maxLength={80}
        aria-label={t("search.topic")}
        placeholder={t("search.topic")}
        {...bind("topic")}
      />
      <label className="flex min-w-0 items-center gap-1 text-text-secondary">
        {t("search.from")}
        <input
          className={field}
          type="date"
          aria-label={t("search.since")}
          max={filters.until}
          {...bind("since")}
        />
      </label>
      <label className="flex min-w-0 items-center gap-1 text-text-secondary">
        {t("search.to")}
        <input
          className={field}
          type="date"
          aria-label={t("search.until")}
          min={filters.since}
          {...bind("until")}
        />
      </label>
      <button
        type="button"
        className="rounded-md text-accent hover:bg-fill-tertiary"
        onClick={() => setFilters(defaults)}
      >
        {t("search.reset")}
      </button>
    </div>
  )
}
