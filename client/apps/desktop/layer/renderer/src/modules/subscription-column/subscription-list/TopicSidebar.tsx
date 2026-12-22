import { cn, stopPropagation } from "@follow/utils"
import { useState } from "react"
import { useTranslation } from "react-i18next"
import { toast } from "sonner"

import { useRouteParams } from "~/hooks/biz/useRouteParams"
import { useTopicAction, useTopics } from "~/lib/topics"

import { feedColumnStyles } from "../styles"
import { ReaderListItem } from "./StarredItem"

const inputClass = "w-full rounded-md bg-fill-quaternary px-2 py-1.5 text-text"
const actionClass = "py-1 text-accent hover:underline"
const words = (input: string) =>
  input
    .split(/[,，]/)
    .map((s) => s.trim())
    .filter(Boolean)

export function TopicSidebar({ view }: { view: number }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const { entryId, isPendingEntry } = useRouteParams()
  const selected = !isPendingEntry && entryId && /^\d+$/.test(entryId) ? entryId : undefined
  const state = useTopics(open ? selected : undefined)
  const { data } = state
  const { mutate, isPending } = useTopicAction()

  return (
    <div onClick={stopPropagation} className="w-full shrink-0">
      <button
        type="button"
        aria-expanded={open}
        className={cn(
          "mt-1 flex h-8 w-full shrink-0 items-center gap-2 rounded-md px-2.5",
          feedColumnStyles.item,
        )}
        onClick={() => setOpen(!open)}
      >
        <i className="i-mgc-book-6-cute-re size-4 text-purple" />
        {t("reader.topics")}
        <i
          className={cn("i-mgc-right-cute-re ml-auto transition-transform", open && "rotate-90")}
        />
      </button>
      {open && state.isError && (
        <button type="button" className="text-xs text-red" onClick={() => state.refetch()}>
          {t("reader.topic_retry")}
        </button>
      )}
      {open && data && (
        <fieldset
          disabled={isPending}
          className="mx-1 my-2 shrink-0 space-y-3 rounded-lg bg-fill-quinary p-2 text-xs text-text-secondary"
        >
          <form
            key={data.interests.join(",")}
            onSubmit={(e) => {
              e.preventDefault()
              const interests = words(String(new FormData(e.currentTarget).get("interests")))
              mutate(
                { path: "settings", body: { interests } },
                { onSuccess: () => toast.success(t("reader.interests_saved")) },
              )
            }}
          >
            <input
              aria-label={t("reader.interests")}
              name="interests"
              className={inputClass}
              defaultValue={data.interests.join(", ")}
              placeholder={t("reader.interests")}
            />
            <button className={actionClass} type="submit">
              {t("reader.save_interests")}
            </button>
          </form>
          <form
            className="space-y-1"
            onSubmit={(e) => {
              e.preventDefault()
              const form = e.currentTarget
              const fields = new FormData(form)
              mutate(
                {
                  path: "topics",
                  body: {
                    name: fields.get("name"),
                    keywords: words(String(fields.get("keywords"))),
                  },
                },
                { onSuccess: () => form.reset() },
              )
            }}
          >
            <input
              name="name"
              className={inputClass}
              aria-label={t("reader.topic_name")}
              placeholder={t("reader.topic_name")}
              maxLength={80}
              required
            />
            <input
              name="keywords"
              className={inputClass}
              aria-label={t("reader.topic_keywords")}
              placeholder={t("reader.topic_keywords")}
            />
            <p>{t("reader.topic_help")}</p>
            <button className={actionClass} type="submit">
              {t("reader.create_topic")}
            </button>
          </form>
          {selected && (
            <div>
              <p>{t("reader.current_article")}</p>
              <div className="flex flex-wrap gap-x-3">
                {(data.rating === "neutral" ? ["more", "less"] : ["neutral"]).map((rating) => (
                  <button
                    type="button"
                    key={rating}
                    className={actionClass}
                    onClick={() => mutate({ path: `feedback/${selected}`, body: { rating } })}
                  >
                    {rating === "more"
                      ? t("reader.more")
                      : rating === "less"
                        ? t("reader.less")
                        : t("reader.reset_feedback")}
                  </button>
                ))}
                {data.separate && (
                  <button
                    type="button"
                    className={actionClass}
                    onClick={() =>
                      mutate({ path: `feedback/${selected}`, body: { separate: false } })
                    }
                  >
                    {t("reader.regroup")}
                  </button>
                )}
              </div>
            </div>
          )}
          {data.topics.map(({ id, name, keywords, following, included }) => {
            const path = `topics/${id}`
            return (
              <div key={id} className="border-t border-fill-tertiary pt-2">
                <p className="truncate font-medium text-text">{name}</p>
                {following && (
                  <form
                    key={keywords.join(",")}
                    onSubmit={(e) => {
                      e.preventDefault()
                      const updated = words(String(new FormData(e.currentTarget).get("keywords")))
                      mutate({ path, body: { keywords: updated } })
                    }}
                  >
                    <input
                      className={inputClass}
                      name="keywords"
                      aria-label={`${t("reader.topic_keywords")} ${name}`}
                      defaultValue={keywords.join(", ")}
                    />
                    <button type="submit" className={actionClass}>
                      {t("reader.save_rule")}
                    </button>
                  </form>
                )}
                <div className="flex flex-wrap gap-x-3">
                  {following && selected && (
                    <button
                      type="button"
                      className={actionClass}
                      aria-label={`${included ? t("reader.remove_from") : t("reader.add_to")} ${name}`}
                      onClick={() =>
                        mutate({ path: `${path}/items/${selected}`, body: { included: !included } })
                      }
                    >
                      {included ? t("reader.remove_manual") : t("reader.add_manual")}
                    </button>
                  )}
                  <button
                    type="button"
                    className="py-1 hover:underline"
                    aria-label={`${following ? t("reader.unfollow") : t("reader.restore")} ${name}`}
                    onClick={() => mutate({ path, body: { following: !following } })}
                  >
                    {following ? t("reader.unfollow") : t("reader.restore")}
                  </button>
                </div>
              </div>
            )
          })}
        </fieldset>
      )}
      {data?.topics
        .filter((topic) => topic.following)
        .map((topic) => (
          <ReaderListItem
            key={topic.id}
            feedId={`topic-${topic.id}`}
            view={view}
            label={topic.name}
            icon="i-mgc-bookmark-cute-re text-purple"
          />
        ))}
    </div>
  )
}
