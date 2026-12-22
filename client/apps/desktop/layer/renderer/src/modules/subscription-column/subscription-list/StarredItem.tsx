import { cn } from "@follow/utils"
import { memo } from "react"
import { useTranslation } from "react-i18next"

import {
  FEED_COLLECTION_LIST,
  FEED_FEATURED,
  FEED_LATER,
  FEED_READ,
  ROUTE_FEED_PENDING,
} from "~/constants/app"
import { useNavigateEntry } from "~/hooks/biz/useNavigateEntry"
import { useRouteFeedId } from "~/hooks/biz/useRouteParams"

import { feedColumnStyles } from "../styles"

export const StarredItem = memo(({ view }: { view: number }) => {
  const { t } = useTranslation()
  return (
    <>
      <ReaderListItem
        view={view}
        feedId={FEED_FEATURED}
        label={t("reader.featured")}
        icon="i-mgc-fire-cute-re text-orange"
      />
      <ReaderListItem
        view={view}
        feedId={ROUTE_FEED_PENDING}
        label={t("reader.all")}
        icon="i-mgc-list-check-cute-re text-text-secondary"
      />
      <ReaderListItem
        view={view}
        feedId={FEED_COLLECTION_LIST}
        label={t("words.starred")}
        icon="i-mgc-star-cute-fi text-amber-500"
      />
      <ReaderListItem
        view={view}
        feedId={FEED_LATER}
        label={t("reader.later")}
        icon="i-mgc-time-cute-re text-blue"
      />
      <ReaderListItem
        view={view}
        feedId={FEED_READ}
        label={t("reader.read")}
        icon="i-mgc-check-cute-re text-green"
      />
    </>
  )
})
StarredItem.displayName = "StarredItem"

export function ReaderListItem({
  feedId,
  view,
  label,
  icon,
}: {
  feedId: string
  view: number
  label: string
  icon: string
}) {
  const active = useRouteFeedId() === feedId
  const navigateEntry = useNavigateEntry()
  return (
    <button
      type="button"
      aria-current={active ? "page" : undefined}
      data-sub={feedId}
      data-active={active}
      className={cn(
        "mt-1 flex h-8 w-full shrink-0 cursor-menu items-center gap-2 rounded-md px-2.5",
        feedColumnStyles.item,
      )}
      onClick={(e) => {
        e.stopPropagation()
        navigateEntry({ entryId: null, feedId, view })
      }}
    >
      <i className={cn(icon, "size-4 -translate-y-px")} />
      <span className="truncate">{label}</span>
    </button>
  )
}
