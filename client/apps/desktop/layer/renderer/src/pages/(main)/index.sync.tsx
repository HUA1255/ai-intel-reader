import { FeedViewType } from "@follow/constants"
import { useSubscriptionStore } from "@follow/store/subscription/store"
import { useContext } from "react"
import { Navigate } from "react-router"

import { getUISettings } from "~/atoms/settings/ui"
import { ReaderHomeContext } from "~/components/ReaderPreferences"
import { ROUTE_ENTRY_PENDING, ROUTE_FEED_PENDING, ROUTE_VIEW_ALL } from "~/constants"
import { computeTimelineTabLists } from "~/hooks/biz/useTimelineList"

export function Component() {
  const readerHome = useContext(ReaderHomeContext)
  const uiSettings = getUISettings()
  const subscriptionState = useSubscriptionStore.getState()

  const hasAudiosSubscription =
    (subscriptionState.feedIdByView[FeedViewType.Audios]?.size ?? 0) > 0 ||
    (subscriptionState.listIdByView[FeedViewType.Audios]?.size ?? 0) > 0

  const hasNotificationsSubscription =
    (subscriptionState.feedIdByView[FeedViewType.Notifications]?.size ?? 0) > 0 ||
    (subscriptionState.listIdByView[FeedViewType.Notifications]?.size ?? 0) > 0

  const { visible } = computeTimelineTabLists({
    timelineTabs: uiSettings.timelineTabs,
    hasAudiosSubscription,
    hasNotificationsSubscription,
  })

  const firstTimeline = visible.find((id) => id !== ROUTE_VIEW_ALL) ?? ROUTE_VIEW_ALL

  const baseline = import.meta.env.VITE_FOLO_BASELINE === "1"
  const home = baseline ? ROUTE_FEED_PENDING : readerHome.feedId
  const timeline = baseline ? firstTimeline : (readerHome.timeline ?? firstTimeline)
  return <Navigate replace to={`/timeline/${timeline}/${home}/${ROUTE_ENTRY_PENDING}`} />
}
