import { ActionButton } from "@follow/components/ui/button/action-button.js"
import { usePageVisibility } from "@follow/hooks"
import { useIsMutating, useMutation, useQuery } from "@tanstack/react-query"
import { atom, useAtom, useAtomValue } from "jotai"
import { useEffect, useRef, useState } from "react"
import { useTranslation } from "react-i18next"

import { useRouteParamsSelector } from "~/hooks/biz/useRouteParams"
import type { ArticleState } from "~/lib/local-reader"
import { articleKey, briefKey, readerFetch } from "~/lib/local-reader"
import { queryClient } from "~/lib/query-client"

import { autoBriefAtom } from "../atoms"

const openArticle = atom<string | null>(null)
const actions = ["title", "translate", "summary", "ask"] as const
type Task = (typeof actions)[number]

type Summary = { summary: string; tags: string[]; relevance: number }
type Brief = { cached: boolean; result: { summary: string; points: string[]; tags: string[] } }

class ArticleUnavailableError extends Error {}

class RateLimitError extends Error {
  constructor(readonly retryAt: Date) {
    super("Model rate limited")
  }
}

async function requestAI(
  entryId: string,
  task: Task | "brief",
  language: string,
  question?: string,
) {
  const response = await readerFetch(`/api/v1/items/${encodeURIComponent(entryId)}/ai`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ task, language, question }),
  })
  if (response.status === 429 && response.headers.has("Retry-After")) {
    const wait = Number(response.headers.get("Retry-After"))
    throw new RateLimitError(new Date(Date.now() + wait * 1000))
  }
  if ([403, 422].includes(response.status)) throw new ArticleUnavailableError()
  if (!response.ok) throw new Error("Model unavailable")
  return response.json()
}

function useAIStatus() {
  return useQuery({
    queryKey: ["reader-ai"],
    queryFn: async () => {
      const response = await readerFetch("/api/v1/ai")
      return response.ok && (await response.json()).enabled === true
    },
    retry: false,
    refetchOnWindowFocus: "always",
    staleTime: 60_000,
  })
}

export function ReaderAIButton({ entryId }: { entryId: string }) {
  const { t } = useTranslation()
  const [active, setActive] = useAtom(openArticle)
  const status = useAIStatus()
  useEffect(() => {
    if (status.data === false) setActive(null)
  }, [status.data, setActive])
  if (!status.data) return null
  const open = active === entryId
  return (
    <ActionButton
      active={open}
      aria-expanded={open}
      tooltip={t("reader.ai_assistant")}
      icon={<i className="i-mgc-translate-2-ai-cute-re" />}
      onClick={() => setActive(open ? null : entryId)}
    />
  )
}

export function ReaderAI({ entryId }: { entryId: string }) {
  const [active, setActive] = useAtom(openArticle)
  if (active !== entryId) return null
  return <Assistant key={entryId} entryId={entryId} close={() => setActive(null)} />
}

export function ReaderBrief({ entryId }: { entryId: string }) {
  const enabled = useAtomValue(autoBriefAtom)
  const status = useAIStatus()
  const selected = useRouteParamsSelector((route) => route.entryId)
  const { data: article } = useQuery<ArticleState>({
    queryKey: articleKey(entryId),
    enabled: false,
  })
  if (!enabled || !status.data || selected !== entryId || !article) return null
  return <BriefCard key={entryId} entryId={entryId} article={article} />
}

function BriefCard({ entryId, article }: { entryId: string; article: ArticleState }) {
  const { t } = useTranslation()
  const visible = usePageVisibility()
  const recovering = useIsMutating({ mutationKey: articleKey(entryId) }) > 0
  const pending = article.content_status === "pending"
  const unavailable = article.content_status === "failed" || article.content_status === "restricted"
  const { data, error, isPending, isFetching, refetch } = useQuery({
    queryKey: briefKey(entryId),
    // Only the visible reader or an explicit retry may start a billed request.
    enabled: false,
    retry: false,
    gcTime: 0,
    networkMode: "always",
    queryFn: async (): Promise<Brief> => {
      try {
        return await requestAI(entryId, "brief", "zh-CN")
      } finally {
        // The service can recover the original even when the model fails.
        if (pending) await queryClient.refetchQueries({ queryKey: ["entry", entryId], exact: true })
      }
    },
  })
  useEffect(() => {
    if (!visible || unavailable || recovering || !isPending || isFetching) return
    const timer = window.setTimeout(() => {
      if (!document.hidden) void refetch({ cancelRefetch: false })
    }, 500)
    return () => window.clearTimeout(timer)
  }, [entryId, visible, unavailable, recovering, isPending, isFetching, refetch])

  const result = data?.result
  return (
    <section
      data-testid="reader-brief"
      aria-label={t("reader.ai_brief")}
      className="mt-6 break-words rounded-xl border border-fill-tertiary bg-fill-quaternary p-4 text-sm leading-relaxed print:hidden"
    >
      <div className="mb-2 flex items-center gap-2">
        <span className="text-xs font-semibold text-accent">AI</span>
        <h2 className="font-semibold">{t("reader.ai_brief")}</h2>
        {data?.cached && (
          <span className="ml-auto text-xs text-text-secondary">{t("reader.ai_cached")}</span>
        )}
      </div>
      <div role="status">
        {unavailable || error instanceof ArticleUnavailableError ? (
          <p className="text-text-secondary">{t("reader.ai_brief_unavailable")}</p>
        ) : isFetching || isPending ? (
          <p className="text-text-secondary">
            {t(pending ? "reader.ai_brief_loading" : "reader.ai_working")}
          </p>
        ) : error ? (
          <div className="text-text-secondary">
            {error instanceof RateLimitError
              ? t("reader.ai_limit", { time: error.retryAt.toLocaleString() })
              : t("reader.ai_error")}
            <button
              type="button"
              disabled={recovering}
              className="rounded-md px-2 py-1 text-accent hover:bg-accent/10 disabled:opacity-50"
              onClick={() => refetch({ cancelRefetch: false })}
            >
              {t("article.retry")}
            </button>
          </div>
        ) : result ? (
          <>
            <p lang="zh-CN">{result.summary}</p>
            <h3 className="mb-1 mt-3 font-semibold">{t("reader.ai_points")}</h3>
            <ul lang="zh-CN" className="list-disc space-y-1 pl-5 marker:text-accent">
              {result.points.map((point) => (
                <li key={point}>{point}</li>
              ))}
            </ul>
            <div className="mt-3 flex flex-wrap gap-2 text-xs text-text-secondary">
              {result.tags.map((tag) => (
                <span key={tag} className="rounded-md bg-fill-secondary px-2 py-1">
                  #{tag}
                </span>
              ))}
            </div>
          </>
        ) : null}
      </div>
    </section>
  )
}

function Assistant({ entryId, close }: { entryId: string; close: () => void }) {
  const { t } = useTranslation()
  const { data: article } = useQuery<ArticleState>({
    queryKey: articleKey(entryId),
    enabled: false,
  })
  const ready = article?.content_status === "ready"
  const [language, setLanguage] = useState("zh-CN")
  const [task, setTask] = useState<Task>()
  const [question, setQuestion] = useState("")
  const panelRef = useRef<HTMLElement>(null)
  useEffect(() => {
    panelRef.current?.scrollIntoView({ block: "nearest" })
  }, [])

  const generation = useMutation({
    mutationFn: async (action: Task): Promise<string | Summary> => {
      const response = await requestAI(
        entryId,
        action,
        language,
        action === "ask" ? question.trim() : undefined,
      )
      return response.result
    },
    retry: false,
    gcTime: 0,
  })
  const button =
    "rounded-md px-2 py-1 text-text-secondary hover:bg-fill-secondary aria-pressed:bg-accent/10 aria-pressed:text-accent disabled:opacity-50"

  return (
    <section
      ref={panelRef}
      aria-label={t("reader.ai_assistant")}
      className="mx-auto mb-5 max-w-3xl rounded-xl bg-fill-quaternary p-3 text-sm print:hidden"
    >
      <div className="flex flex-wrap items-center gap-1">
        <button type="button" className={button} onClick={close}>
          {t("reader.ai_original")}
        </button>
        {actions.map((action) => (
          <button
            type="button"
            key={action}
            className={button}
            aria-pressed={task === action}
            disabled={generation.isPending || (action !== "title" && !ready)}
            onClick={() => {
              setTask(action)
              generation.reset()
              if (action !== "ask") generation.mutate(action)
            }}
          >
            {t(`reader.ai_${action}`)}
          </button>
        ))}
        <select
          aria-label={t("reader.ai_language")}
          className="ml-auto rounded-md bg-background px-2 py-1"
          value={language}
          disabled={generation.isPending}
          onChange={(event) => {
            setLanguage(event.target.value)
            generation.reset()
            setTask(undefined)
          }}
        >
          <option value="zh-CN">简体中文</option>
          <option value="en">English</option>
          <option value="ja">日本語</option>
        </select>
      </div>
      <p className="my-2 px-2 text-xs text-text-secondary">{t("reader.ai_notice")}</p>
      {ready && task === "ask" && (
        <form
          className="flex items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            if (question.trim() && !generation.isPending) generation.mutate("ask")
          }}
        >
          <input
            className="min-w-0 flex-1 rounded-lg bg-background px-3 py-2"
            maxLength={1000}
            value={question}
            disabled={generation.isPending}
            placeholder={t("reader.ai_prompt")}
            onChange={(event) => {
              setQuestion(event.target.value)
              generation.reset()
            }}
          />
          <button
            type="submit"
            className={button}
            disabled={!question.trim() || generation.isPending}
          >
            {t("reader.ai_submit")}
          </button>
        </form>
      )}
      <div
        role="status"
        className="max-h-[40vh] overflow-auto whitespace-pre-wrap break-words px-2 leading-relaxed"
      >
        {generation.isPending && t("reader.ai_working")}
        {generation.isError && (
          <div>
            {generation.error instanceof RateLimitError
              ? t("reader.ai_limit", { time: generation.error.retryAt.toLocaleString() })
              : t("reader.ai_error")}
            {task && (task === "title" || ready) && (
              <button type="button" className={button} onClick={() => generation.mutate(task)}>
                {t("article.retry")}
              </button>
            )}
          </div>
        )}
        {generation.data && task && (
          <>
            <div className="my-2 text-xs font-medium text-accent">
              AI · {t(`reader.ai_${task}`)}
            </div>
            <div lang={language}>
              {typeof generation.data === "string" ? (
                generation.data
              ) : (
                <>
                  <p>{generation.data.summary}</p>
                  <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-text-secondary">
                    {generation.data.tags.map((tag) => (
                      <span key={tag} className="rounded-md bg-fill-secondary px-2 py-1">
                        #{tag}
                      </span>
                    ))}
                    {t("reader.ai_relevance", { score: generation.data.relevance })}
                  </div>
                </>
              )}
            </div>
          </>
        )}
      </div>
    </section>
  )
}
