import { useEntry } from "@follow/store/entry/hooks"
import { clsx } from "@follow/utils/utils"
import type { FC, Key } from "react"
import { Fragment, memo, useMemo } from "react"

import { RelativeTime } from "~/components/ui/datetime"
import { useRouteParams } from "~/hooks/biz/useRouteParams"
import { publicationDate } from "~/lib/publication-date"

import { EntryVirtualListItem } from "../item"
import { DateItem } from "./DateItem"

interface VirtualRowItemProps {
  virtualRowKey: Key
  entriesIds: string[]
  virtualRowIndex: number
  view: any
  transform: string
  isStickyItem: boolean
  isActiveStickyItem: boolean
  measureElement: (element: Element | null) => void
  currentFeedTitle?: string
}

const EntryHeadDateItem: FC<{
  entryId: string
  isSticky?: boolean
}> = ({ entryId, isSticky }) => {
  const entry = useEntry(entryId, (state) => {
    return { insertedAt: state.insertedAt, publishedAt: publicationDate(state) }
  })

  const { listId, view } = useRouteParams()

  if (!entry) return null
  // Match the grouping in useEntriesByView: lists are grouped by insertion time
  const time = listId ? entry.insertedAt : entry.publishedAt
  if (!time)
    return (
      <div className="h-9 bg-background px-3 font-bold">
        <RelativeTime date={null} />
      </div>
    )
  const date = time.toDateString()

  return <DateItem isSticky={isSticky} date={date} view={view} />
}

export const VirtualRowItem: FC<VirtualRowItemProps> = memo(
  ({
    virtualRowKey,
    entriesIds,
    virtualRowIndex,
    view,
    transform,
    isStickyItem,
    isActiveStickyItem,
    measureElement,
    currentFeedTitle,
  }) => {
    return (
      <Fragment key={virtualRowKey}>
        {isStickyItem && (
          <div
            className={clsx(
              isActiveStickyItem
                ? "sticky top-0 z-[1]"
                : "absolute left-0 top-0 w-full will-change-transform",
            )}
            style={
              !isActiveStickyItem
                ? {
                    transform,
                  }
                : undefined
            }
          >
            <EntryHeadDateItem
              entryId={entriesIds[virtualRowIndex]!}
              isSticky={isActiveStickyItem}
            />
          </div>
        )}

        <EntryVirtualListItem
          currentFeedTitle={currentFeedTitle}
          entryId={entriesIds[virtualRowIndex]!}
          view={view}
          data-index={virtualRowIndex}
          style={useMemo(
            () => ({
              transform,
              paddingTop: isStickyItem ? "2rem" : undefined,
            }),
            [transform, isStickyItem],
          )}
          ref={measureElement}
        />
      </Fragment>
    )
  },
)
