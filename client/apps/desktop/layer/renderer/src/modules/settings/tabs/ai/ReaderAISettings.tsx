import { Button } from "@follow/components/ui/button/index.js"
import { Input } from "@follow/components/ui/input/index.js"
import { Label } from "@follow/components/ui/label/index.js"
import { Switch } from "@follow/components/ui/switch/index.js"
import { useQuery } from "@tanstack/react-query"
import { useAtom } from "jotai"
import { useState } from "react"
import { useTranslation } from "react-i18next"

import { readerFetch } from "~/lib/local-reader"
import { queryClient } from "~/lib/query-client"
import { formatReaderAIError, ReaderAIError } from "~/lib/reader-ai-error"
import { autoBriefAtom } from "~/modules/entry-content/atoms"

const endpoint = "/api/v1/ai/settings"

type Settings = {
  enabled: boolean
  model: string
  daily_limit: number
  key_source: "none" | "environment" | "local"
}

export function ReaderAISettings() {
  const { t } = useTranslation()
  const settings = useQuery({
    queryKey: ["reader-ai-settings"],
    queryFn: async (): Promise<Settings | null> => {
      const response = await readerFetch(endpoint)
      if (response.status === 403) return null
      if (!response.ok) throw new Error("Cannot load AI settings")
      return response.json()
    },
    retry: false,
    gcTime: 0,
  })
  if (settings.isPending) return <p>{t("reader.ai_loading")}</p>
  if (!settings.data) {
    return (
      <div className="space-y-5">
        <p role={settings.isError ? "alert" : undefined}>
          {t(settings.isError ? "reader.ai_settings_error" : "reader.ai_local_only")}
        </p>
        <AutoBriefSetting />
      </div>
    )
  }
  return <SettingsEditor initial={settings.data} />
}

function AutoBriefSetting() {
  const { t } = useTranslation()
  const [enabled, setEnabled] = useAtom(autoBriefAtom)
  return (
    <div className="flex items-center justify-between gap-3 text-sm">
      <div>
        <div className="font-medium">{t("reader.ai_auto_brief")}</div>
        <p className="mt-1 text-xs leading-relaxed text-text-secondary">
          {t("reader.ai_auto_brief_note")}
        </p>
      </div>
      <Switch
        aria-label={t("reader.ai_auto_brief")}
        checked={enabled}
        onCheckedChange={setEnabled}
      />
    </div>
  )
}

function SettingsEditor({ initial }: { initial: Settings }) {
  const { t } = useTranslation()
  const [enabled, setEnabled] = useState(initial.enabled)
  const [model, setModel] = useState(initial.model)
  const [limit, setLimit] = useState(String(initial.daily_limit))
  const [source, setSource] = useState(initial.key_source)
  // Keep the draft out of synchronized preferences and query/mutation caches.
  const [key, setKey] = useState<string | null>("")
  const [pending, setPending] = useState(false)
  const [message, setMessage] = useState("")
  const hasKey = key !== null && (source !== "none" || !!key.trim())
  const invalid =
    !model.trim() || !limit || !Number.isInteger(+limit) || +limit < 0 || +limit > 2147483647
  const submit = async (test: boolean) => {
    setPending(true)
    setMessage("")
    try {
      const response = await readerFetch(test ? `${endpoint}/test` : endpoint, {
        method: test ? "POST" : "PUT",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          enabled,
          model: model.trim(),
          daily_limit: +limit,
          key: key === null ? "" : key.trim() || undefined,
        }),
      })
      if (test && !response.ok && response.status !== 403 && response.status !== 422) {
        setMessage(formatReaderAIError(new ReaderAIError(response), t))
        return
      }
      if (!response.ok) throw new Error("Cannot apply AI settings")
      if (test) {
        setMessage(t("reader.ai_connected"))
        return
      }
      const saved: Settings = await response.json()
      setKey("")
      setSource(saved.key_source)
      setModel(saved.model)
      setEnabled(saved.enabled)
      await queryClient.cancelQueries({ queryKey: ["reader-ai"] })
      queryClient.setQueryData(["reader-ai"], saved.enabled)
      queryClient.setQueryData(["reader-ai-settings"], saved)
      if (saved.enabled && saved.model !== initial.model) {
        await queryClient.resetQueries({ queryKey: ["reader-brief"] })
      }
      setMessage(t("reader.ai_saved"))
    } catch {
      setMessage(t("reader.ai_settings_error"))
    } finally {
      setPending(false)
    }
  }

  return (
    <fieldset
      disabled={pending}
      className="space-y-5 text-sm text-text"
      onChange={() => setMessage("")}
    >
      <div className="flex items-center justify-between gap-3 rounded-xl bg-fill-quaternary p-4">
        <div>
          <div className="font-medium">{t("reader.ai_enable")}</div>
          <p className="mt-1 text-xs text-text-secondary">OpenCode Go</p>
        </div>
        <Switch
          aria-label={t("reader.ai_enable")}
          checked={enabled}
          disabled={pending || key === null}
          onCheckedChange={(value) => {
            setMessage("")
            setEnabled(value)
          }}
        />
      </div>
      <AutoBriefSetting />
      <div className="space-y-2">
        <Label htmlFor="reader-ai-key">{t("reader.ai_key")}</Label>
        <div className="flex items-center gap-2">
          <Input
            id="reader-ai-key"
            className="min-w-0 flex-1"
            type="password"
            autoComplete="new-password"
            maxLength={4096}
            value={key ?? ""}
            disabled={key === null}
            placeholder={t("reader.ai_key_hint")}
            onChange={(event) => setKey(event.target.value)}
          />
          {source !== "none" && (
            <Button
              type="button"
              variant="ghost"
              buttonClassName="shrink-0 whitespace-nowrap"
              onClick={() => {
                setKey(key === null ? "" : null)
                setEnabled(false)
                setMessage("")
              }}
            >
              {key === null ? t("reader.ai_undo") : t("reader.ai_clear")}
            </Button>
          )}
        </div>
        <p className="text-xs text-text-secondary">
          {key === null ? t("reader.ai_clearing") : t(`reader.ai_source_${source}`)}
        </p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-2">
          <Label htmlFor="reader-ai-model">{t("reader.ai_model")}</Label>
          <Input
            id="reader-ai-model"
            value={model}
            maxLength={128}
            onChange={(event) => setModel(event.target.value)}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="reader-ai-limit">{t("reader.ai_daily")}</Label>
          <Input
            id="reader-ai-limit"
            type="number"
            min={0}
            max={2147483647}
            value={limit}
            onChange={(event) => setLimit(event.target.value)}
          />
        </div>
      </div>
      <p className="text-xs leading-relaxed text-text-secondary">{t("reader.ai_settings_note")}</p>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <span role="status" className="mr-auto text-xs text-text-secondary">
          {pending ? t("reader.ai_working") : message}
        </span>
        <Button
          type="button"
          variant="ghost"
          disabled={pending || invalid || !hasKey || +limit === 0}
          onClick={() => submit(true)}
        >
          {t("reader.ai_test")}
        </Button>
        <Button
          type="button"
          disabled={pending || invalid || (enabled && !hasKey)}
          onClick={() => submit(false)}
        >
          {t("reader.ai_save")}
        </Button>
      </div>
    </fieldset>
  )
}
