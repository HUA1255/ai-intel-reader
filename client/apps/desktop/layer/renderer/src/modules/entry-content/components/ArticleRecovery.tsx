import { Button } from "@follow/components/ui/button/index.js"
import { useIsFetching, useIsMutating, useMutation } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"

import type { ArticleState } from "~/lib/local-reader"
import { articleKey, briefKey, fetchArticle } from "~/lib/local-reader"

export function ArticleRecovery({ entryId, article }: { entryId: string; article: ArticleState }) {
  const { t } = useTranslation()
  const mutationKey = articleKey(entryId)
  const { mutate, error } = useMutation({
    mutationKey,
    mutationFn: () => fetchArticle(entryId),
    retry: false,
  })
  const fetchingBrief = useIsFetching({ queryKey: briefKey(entryId) }) > 0
  const recovering = useIsMutating({ mutationKey }) > 0
  const isPending = recovering || (article.content_status === "pending" && fetchingBrief)
  const [now, setNow] = useState(Date.now)
  const retryAt = Date.parse(article.retry_at ?? "")
  const waiting = retryAt > now
  useEffect(() => {
    if (!waiting) return
    const timer = window.setTimeout(() => setNow(Date.now()), Math.min(60_000, retryAt - now))
    return () => window.clearTimeout(timer)
  }, [now, retryAt, waiting])

  const ready = article.content_status === "ready"
  if (ready && !article.canFetch) return null
  const failure = article.content_error || (error && t("entry_content.network_error"))
  const paused =
    article.content_status === "restricted" || (article.content_error && !article.retry_at)
  return (
    <div className="mx-auto mb-5 flex max-w-3xl flex-wrap items-center gap-2 px-6 text-sm text-text-secondary sm:px-12">
      {/^https?:\/\//i.test(article.url) && (
        <a
          className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-accent hover:bg-accent/10 focus-visible:ring-2 focus-visible:ring-accent"
          href={article.url}
          target="_blank"
          rel="noopener noreferrer"
        >
          <i className="i-mgc-external-link-cute-re" />
          {t("article.original")}
        </a>
      )}
      <span role="status">
        {isPending
          ? t("article.loading")
          : failure ||
            (!ready && t(article.hasSummary ? "article.summary_only" : "article.pending"))}
        {paused && t("article.paused")}
        {waiting && t("article.wait", { time: new Date(retryAt).toLocaleString() })}
      </span>
      {article.canFetch && !paused && (
        <Button
          type="button"
          size="sm"
          variant={ready ? "ghost" : "outline"}
          isLoading={isPending}
          disabled={recovering || fetchingBrief || waiting}
          onClick={() => mutate()}
        >
          {failure ? t("article.retry") : ready ? t("article.update") : t("article.fetch")}
        </Button>
      )}
    </div>
  )
}
