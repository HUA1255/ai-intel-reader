import { Button } from "@follow/components/ui/button/index.js"
import { Input } from "@follow/components/ui/input/index.js"
import { subscriptionSyncService } from "@follow/store/subscription/store"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useTranslation } from "react-i18next"

import { readerFetch } from "~/lib/local-reader"

type ChannelName = "ithome" | "sina" | "algolia"

type Discovery = {
  channels: {
    source: ChannelName
    status: string
    error: string | null
    next_at: string | null
    last_success_at: string | null
  }[]
  candidates: {
    domain: string
    hits: {
      source: ChannelName
      rank: number
      title: string
      url: string
      sampled_at: string
    }[]
  }[]
}

const queryKey = ["reader", "sources", "discovery"]

async function loadDiscovery(): Promise<Discovery> {
  const response = await readerFetch("/api/v1/discovery")
  if (!response.ok) throw response
  return response.json()
}

export const ReaderDiscovery = () => {
  const { t } = useTranslation("settings")
  const [open, setOpen] = useState(false)
  const client = useQueryClient()
  const { data, isError } = useQuery({
    queryKey,
    queryFn: loadDiscovery,
    enabled: open,
    refetchInterval: (query) =>
      query.state.data?.channels.some((channel) => channel.status === "running") ? 1000 : 30000,
  })
  const action = useMutation({
    mutationFn: async ({ path, form }: { path: string; form?: FormData }) => {
      const response = await readerFetch(`/api/v1/discovery/${path}`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: form && JSON.stringify(Object.fromEntries(form)),
      })
      if (!response.ok) throw response
      if (!form) return
      const report = await response.json()
      if (report.failed.length) throw new Error("Subscription import failed")
      await subscriptionSyncService.fetch()
      return report.fetch_failed.length > 0
    },
    onSettled: () => client.invalidateQueries({ queryKey: ["reader", "sources"] }),
  })

  return (
    <details
      className="rounded-lg bg-fill-quaternary p-3 text-sm"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary className="cursor-pointer font-medium">{t("discovery.title")}</summary>
      <div className="mt-2 space-y-2">
        {data?.channels.map((channel) => (
          <div key={channel.source} className="flex flex-wrap items-center gap-2">
            <span>{t(`discovery.${channel.source}`)}</span>
            {channel.status === "disabled" ? (
              <span className="text-xs text-text-secondary">{t("discovery.disabled")}</span>
            ) : (
              <Button
                size="sm"
                variant="outline"
                disabled={action.isPending || channel.status === "running"}
                onClick={() => action.mutate({ path: `${channel.source}/refresh` })}
              >
                {channel.status === "running" ? t("sources.refreshing") : t("discovery.refresh")}
              </Button>
            )}
            {channel.error && <span className="text-xs text-orange">{channel.error}</span>}
            {channel.last_success_at && (
              <span className="text-xs text-text-secondary">
                {t("discovery.success")} {new Date(channel.last_success_at).toLocaleString()}
              </span>
            )}
            {channel.next_at && (
              <span className="text-xs text-text-secondary">
                {t("sources.next")} {new Date(channel.next_at).toLocaleString()}
              </span>
            )}
          </div>
        ))}
        {data && !data.candidates.length && (
          <p className="text-text-secondary">{t("discovery.empty")}</p>
        )}
        {(action.isError || isError) && (
          <p role="alert" className="text-red">{t("sources.error")}</p>
        )}
        {action.data && <p role="status" className="text-orange">{t("discovery.failed")}</p>}
        {data?.candidates.map(({ domain, hits }) => (
          <div
            key={domain}
            data-testid={`candidate-${domain}`}
            className="space-y-2 border-t border-fill-tertiary pt-2"
          >
            <div className="flex items-center justify-between gap-2">
              <strong className="break-all">{domain}</strong>
              <Button
                size="sm"
                variant="ghost"
                disabled={action.isPending}
                onClick={() => action.mutate({ path: `${encodeURIComponent(domain)}/reject` })}
              >
                {t("discovery.reject")}
              </Button>
            </div>
            <ul className="max-h-48 space-y-1 overflow-auto">
              {hits.map((hit) => (
                <li key={hit.source + hit.url}>
                  <a
                    className="break-words text-blue hover:underline"
                    href={hit.url}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {hit.title}
                  </a>
                  <p className="text-xs text-text-secondary">
                    {t(`discovery.${hit.source}`)} #{hit.rank} · {new Date(hit.sampled_at).toLocaleString()}
                  </p>
                </li>
              ))}
            </ul>
            <form
              className="flex flex-wrap items-center gap-2"
              onSubmit={(event) => {
                event.preventDefault()
                action.mutate({
                  path: `${encodeURIComponent(domain)}/subscribe`,
                  form: new FormData(event.currentTarget),
                })
              }}
            >
              <Input
                name="url"
                type="url"
                required
                className="min-w-40 flex-1"
                aria-label={t("discovery.feed", { domain })}
                placeholder={t("discovery.feed", { domain })}
              />
              <Button size="sm" type="submit" disabled={action.isPending}>
                {t("discovery.confirm")}
              </Button>
            </form>
          </div>
        ))}
      </div>
    </details>
  )
}
