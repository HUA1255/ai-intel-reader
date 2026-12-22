import { ActionButton } from "@follow/components/ui/button/action-button.js"
import { Button } from "@follow/components/ui/button/index.js"
import { Popover, PopoverContent, PopoverTrigger } from "@follow/components/ui/popover/index.jsx"
import { useEntry } from "@follow/store/entry/hooks"
import { useFeedById } from "@follow/store/feed/hooks"
import { use, useMemo, useState } from "react"
import { useTranslation } from "react-i18next"
import { toast } from "sonner"

import type { Templates } from "~/lib/agent-templates"
import { articleText, formatInstruction, presets, TemplatesContext } from "~/lib/agent-templates"
import { readerFetch } from "~/lib/local-reader"
import { publicationDate } from "~/lib/publication-date"

export function AgentCopy({ entryId, inList }: { entryId: string; inList?: boolean }) {
  const { t } = useTranslation()
  const entry = useEntry(entryId, (state) => ({
    feedId: state.feedId,
    url: state.url,
    title: state.title,
    publishedAt: publicationDate(state),
    content: state.content,
  }))
  const feed = useFeedById(entry?.feedId)
  const settings = use(TemplatesContext)
  const [open, setOpen] = useState(false)
  const [manual, setManual] = useState("")
  const [draft, setDraft] = useState<Templates | null>(null)
  const [kind, setKind] = useState<keyof typeof presets>("translate")
  const [saving, setSaving] = useState(false)
  const [includeBody, setIncludeBody] = useState(false)
  const body = useMemo(
    () => (includeBody && entry?.content ? articleText(entry.content) : ""),
    [includeBody, entry?.content],
  )
  if (!entry?.url || !feed || !settings) return null

  const { templates, setTemplates } = settings
  const fields = {
    title: entry.title ?? "",
    source: feed.title ?? "",
    url: entry.url,
    published_at: entry.publishedAt?.toISOString().slice(0, 10) ?? "未披露",
  }
  const preview = draft
    ? formatInstruction(draft[kind], fields) + (body ? `\n\n正文：\n${body}` : "")
    : ""
  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      setManual(text)
      setOpen(true)
      return
    }
    setOpen(false)
    toast.success(t("entry_content.selection_toolbar.copied"))
  }
  const save = async () => {
    if (!draft) return
    setSaving(true)
    try {
      const response = await readerFetch("/api/v1/me/settings", {
        method: "PATCH",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ templates: draft }),
      })
      if (!response.ok) throw response
      setTemplates(draft)
      setOpen(false)
    } catch {
      toast.error(t("entry_content.network_error"))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div
      className={
        inList
          ? "pointer-coarse:opacity-100 absolute right-2 top-2 z-10 rounded-md bg-background opacity-0 shadow-sm hover:opacity-100 group-focus-within/entry-row:opacity-100 group-hover/entry-row:opacity-100 has-[[aria-expanded=true]]:opacity-100"
          : "flex items-center rounded-md bg-fill-quaternary"
      }
    >
      {!inList && (
        <ActionButton
          tooltip={t("reader.agent_copy")}
          tooltipDescription={t(`reader.agent_${templates.default}`)}
          icon={<i className="i-mgc-copy-cute-re" />}
          onClick={() => copy(formatInstruction(templates[templates.default], fields))}
        />
      )}
      <Popover
        open={open}
        onOpenChange={(value) => {
          setDraft(value ? templates : null)
          setManual("")
          setIncludeBody(false)
          setKind(templates.default)
          setOpen(value)
        }}
      >
        <PopoverTrigger asChild>
          <ActionButton
            className={inList ? "text-base" : "w-5 text-base"}
            tooltip={t(inList ? "reader.agent_options" : "reader.agent_menu")}
            icon={<i className={inList ? "i-mgc-copy-cute-re" : "i-mingcute-down-line"} />}
          />
        </PopoverTrigger>
        <PopoverContent
          align="end"
          collisionPadding={8}
          className="max-h-[var(--radix-popover-content-available-height)] w-[26rem] max-w-[calc(100vw-1rem)] overflow-y-auto rounded-xl text-sm"
        >
          {manual ? (
            <label className="flex flex-col gap-2">
              {t("reader.agent_manual")}
              <textarea
                readOnly
                rows={8}
                className="select-text rounded-lg border bg-fill-quaternary p-2"
                value={manual}
                ref={(node) => {
                  node?.focus({ preventScroll: true })
                  node?.select()
                }}
              />
            </label>
          ) : (
            draft && (
              <div className="flex flex-col gap-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex rounded-lg bg-fill-tertiary p-0.5">
                    {(["translate", "store"] as const).map((name) => (
                      <button
                        type="button"
                        key={name}
                        aria-pressed={kind === name}
                        onClick={() => setKind(name)}
                        className="rounded-md px-3 py-1 aria-pressed:bg-background aria-pressed:shadow-sm"
                      >
                        {t(`reader.agent_${name}`)}
                      </button>
                    ))}
                  </div>
                  <label className="flex items-center gap-1.5">
                    <input
                      type="radio"
                      checked={draft.default === kind}
                      onChange={() => setDraft({ ...draft, default: kind })}
                    />
                    {t("reader.agent_default")}
                  </label>
                </div>
                <div className="flex items-center justify-between">
                  <span className="font-medium">{t("reader.agent_edit")}</span>
                  <Button
                    variant="text"
                    size="sm"
                    onClick={() => setDraft({ ...draft, [kind]: presets[kind] })}
                  >
                    {t("reader.agent_reset")}
                  </Button>
                </div>
                <textarea
                  aria-label={t("reader.agent_edit")}
                  rows={6}
                  className="select-text rounded-lg border bg-fill-quaternary p-2"
                  value={draft[kind]}
                  onChange={(event) => setDraft({ ...draft, [kind]: event.target.value })}
                />
                <div className="flex items-center justify-between">
                  <span className="font-medium">{t("reader.agent_preview")}</span>
                  {entry.content && (
                    <label className="flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={includeBody}
                        onChange={(event) => setIncludeBody(event.target.checked)}
                      />
                      {t("reader.agent_body")}
                    </label>
                  )}
                </div>
                <textarea
                  readOnly
                  aria-label={t("reader.agent_preview")}
                  rows={6}
                  className="select-text rounded-lg bg-fill-tertiary p-2"
                  value={preview}
                />
                <div className="flex flex-wrap items-center justify-end gap-2">
                  <Button
                    size="sm"
                    variant="text"
                    buttonClassName="mr-auto"
                    onClick={() => copy(fields.url)}
                  >
                    {t("reader.agent_link")}
                  </Button>
                  <Button size="sm" variant="outline" isLoading={saving} onClick={save}>
                    {t("words.save", { ns: "common" })}
                  </Button>
                  <Button size="sm" onClick={() => copy(preview)}>
                    {t("words.copy", { ns: "common" })}
                  </Button>
                </div>
              </div>
            )
          )}
        </PopoverContent>
      </Popover>
    </div>
  )
}
