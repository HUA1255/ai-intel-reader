import { Button } from "@follow/components/ui/button/index.js"
import { Input } from "@follow/components/ui/input/index.js"
import { getViewList } from "@follow/constants"
import { subscriptionSyncService } from "@follow/store/subscription/store"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useRef } from "react"
import { useTranslation } from "react-i18next"

import { useDialog } from "~/components/ui/modal/stacked/hooks"
import { downloadBlob } from "~/lib/export"
import { readerFetch, saveSubscriptionView } from "~/lib/local-reader"

import { ReaderDiscovery } from "./reader-discovery"

type Source = {
  id: string
  title: string
  url: string
  category: string
  view: number
  paused: boolean
  error: string | null
  checked_at: string | null
  next_at: string | null
}

type Run = {
  source: string
  status: string
  error: string | null
  finished_at: string | null
}

type ImportReport = {
  added: unknown[]
  skipped: unknown[]
  failed: { title: string; reason: string }[]
  fetch_failed: { title: string; reason: string }[]
}

async function request(path: string, options?: RequestInit) {
  const result = await readerFetch(`/api/v1/${path}`, options)
  if (!result.ok) throw result
  return result
}

export async function exportSources() {
  const response = await request("export")
  downloadBlob(await response.blob(), "feeds.opml")
}

async function getSources() {
  const [sources, runs] = await Promise.all([request("sources"), request("runs")])
  return {
    sources: (await sources.json()).sources as Source[],
    runs: (await runs.json()).runs as Run[],
  }
}

const queryKey = ["reader", "sources"]

function useSourceMutation<T, R>(mutationFn: (value: T) => Promise<R>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: async () => {
      await Promise.all([client.invalidateQueries({ queryKey }), subscriptionSyncService.fetch()])
    },
  })
}

export const ReaderSources = () => {
  const { t } = useTranslation("settings")
  const fileInputRef = useRef<HTMLInputElement>(null)
  const formRef = useRef<HTMLFormElement>(null)
  const { data, isError, refetch } = useQuery({
    queryKey,
    queryFn: getSources,
    refetchInterval: (query) =>
      query.state.data?.runs.some((run) => run.status === "running") ? 1000 : 30000,
  })
  const backup = useMutation({ mutationFn: exportSources })
  const migration = useSourceMutation(async (input: FormData | File): Promise<ImportReport> => {
    const isFile = input instanceof File
    const response = await request(isFile ? "import" : "sources", {
      method: "POST",
      headers: { "content-type": isFile ? "application/xml" : "application/json" },
      body: isFile ? await input.text() : JSON.stringify(Object.fromEntries(input)),
    })
    if (!isFile) formRef.current?.reset()
    return response.json()
  })
  const report = migration.data
  return (
    <section className="mt-4 space-y-4 pb-8" data-testid="reader-sources">
      <form
        className="flex flex-wrap items-center gap-2"
        ref={formRef}
        onSubmit={(event) => {
          event.preventDefault()
          migration.mutate(new FormData(event.currentTarget))
        }}
      >
        <Input
          className="min-w-44 flex-[2]"
          type="url"
          name="url"
          required
          placeholder={t("sources.url")}
          aria-label={t("sources.url")}
        />
        <Input
          className="min-w-28 flex-1"
          name="category"
          list="source-folders"
          placeholder={t("sources.group")}
          aria-label={t("sources.group")}
        />
        <datalist id="source-folders">
          {[...new Set(data?.sources.map((s) => s.category))].map((name) => (
            <option key={name} value={name} />
          ))}
        </datalist>
        <Button type="submit" isLoading={migration.isPending}>
          {t("sources.add")}
        </Button>
      </form>
      <div className="flex flex-wrap gap-2">
        <input
          hidden
          type="file"
          ref={fileInputRef}
          accept=".opml,.xml"
          onChange={(event) => {
            const file = event.target.files?.[0]
            event.target.value = ""
            if (file) migration.mutate(file)
          }}
        />
        <Button
          size="sm"
          variant="outline"
          disabled={migration.isPending}
          onClick={() => fileInputRef.current?.click()}
        >
          {t("sources.import")}
        </Button>
        <Button
          size="sm"
          variant="outline"
          isLoading={backup.isPending}
          onClick={() => backup.mutate()}
        >
          {t("sources.export")}
        </Button>
      </div>
      <ReaderDiscovery />
      {report && (
        <div role="status" className="space-y-1 text-sm text-text-secondary">
          <p>
            {t("sources.report", {
              added: report.added.length,
              skipped: report.skipped.length,
              failed: report.failed.length,
              refresh: report.fetch_failed.length,
            })}
          </p>
          {[...report.failed, ...report.fetch_failed].map(({ title, reason }, index) => (
            <p key={index} className="break-all text-orange">
              {title} · {reason}
            </p>
          ))}
        </div>
      )}
      {(isError || migration.isError || backup.isError) && (
        <p role="alert" className="text-sm text-red">
          {t("sources.error")}
        </p>
      )}
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">{t("feeds.subscription")}</h2>
        <Button size="sm" variant="ghost" onClick={() => refetch()}>
          {t("sources.sync")}
        </Button>
      </div>
      <ul className="divide-y divide-fill-tertiary">
        {data?.sources.map((source) => (
          <SourceRow
            key={source.id}
            source={source}
            run={data.runs.find((run) => run.source === source.id)}
          />
        ))}
      </ul>
    </section>
  )
}

const SourceRow = ({ source, run }: { source: Source; run?: Run }) => {
  const { t } = useTranslation("settings")
  const { ask } = useDialog()
  const move = useSourceMutation((view: number) => saveSubscriptionView(source.id, view))
  const change = useSourceMutation(async (action: "refresh" | "pause" | "delete") => {
    const path = `sources/${source.id}`
    if (action === "refresh") return request(`${path}/refresh`, { method: "POST" })
    if (action === "delete") return request(path, { method: "DELETE" })
    return request(path, {
      method: "PATCH",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ paused: !source.paused }),
    })
  })
  const refreshing = run?.status === "running"
  const recent =
    run?.finished_at &&
    (!source.checked_at || Date.parse(run.finished_at) >= Date.parse(source.checked_at))
  const error = source.error || (recent && run?.error)
  return (
    <li className="space-y-2 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0 flex-1 basis-44">
          <p className="truncate font-medium" title={source.title}>
            {source.title}
          </p>
          <p className="truncate text-xs text-text-secondary" title={source.url}>
            {source.category} · {source.url}
          </p>
        </div>
        <div className="flex items-center gap-1">
          <select
            aria-label={source.title}
            className="rounded-md bg-fill-secondary px-2 py-1 text-sm"
            value={source.view}
            disabled={move.isPending}
            onChange={(event) => move.mutate(Number(event.currentTarget.value))}
          >
            {getViewList().map((item) => (
              <option key={item.view} value={item.view}>
                {t(item.name, { ns: "common" })}
              </option>
            ))}
          </select>
          <Button
            variant="outline"
            size="sm"
            disabled={source.paused || change.isPending || refreshing}
            onClick={() => change.mutate("refresh")}
          >
            {refreshing ? t("sources.refreshing") : t("sources.refresh")}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={change.isPending || refreshing}
            onClick={() => change.mutate("pause")}
          >
            {source.paused ? t("sources.resume") : t("sources.pause")}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={change.isPending || refreshing}
            onClick={() =>
              ask({
                title: t("sources.remove"),
                message: t("sources.warning", { name: source.title }),
                variant: "danger",
                confirmText: t("sources.confirm"),
                onConfirm: () => change.mutate("delete"),
              })
            }
          >
            {t("sources.remove")}
          </Button>
        </div>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-text-secondary" role="status">
        {source.paused && <span>{t("sources.paused")}</span>}
        {!refreshing && error && <span className="text-orange">{error}</span>}
        {!error && recent && run?.status === "success" && (
          <span className="text-green">{t("sources.success")}</span>
        )}
        {source.checked_at && (
          <span>
            {t("sources.checked")} {new Date(source.checked_at).toLocaleString()}
          </span>
        )}
        {source.next_at && (
          <span>
            {t("sources.next")} {new Date(source.next_at).toLocaleString()}
          </span>
        )}
        {(change.isError || move.isError) && (
          <span role="alert" className="text-red">
            {t("sources.error")}
          </span>
        )}
      </div>
    </li>
  )
}
