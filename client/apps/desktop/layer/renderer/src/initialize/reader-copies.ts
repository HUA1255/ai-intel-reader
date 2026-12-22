import { getReadonlyRoute } from "@follow/components/atoms/route.js"
import { FeedViewType } from "@follow/constants"
import { collectionActions, useCollectionStore } from "@follow/store/collection/store"
import { entryActions, useEntryStore } from "@follow/store/entry/store"
import { getSubscriptionByFeedId } from "@follow/store/subscription/getter"

import { navigateEntry } from "~/hooks/biz/useNavigateEntry"
import { readerFetch } from "~/lib/local-reader"
import { queryClient } from "~/lib/query-client"

const itemKeys = new Set([
  "entry",
  "reader-article",
  "reader-brief",
  "reader-position",
  "reader-topics",
])
const listKeys = new Set(["entries", "reader-search", "reader-alternatives"])

type Snapshot = { id: string; read: boolean; starred: boolean }

async function refreshStates(states: Snapshot[]) {
  const entries = useEntryStore.getState().data
  const updates = states.flatMap(({ id, read }) => {
    const current = entries[id]
    return current && current.read !== read ? [{ ...current, read }] : []
  })
  entryActions.upsertManyInSession(updates)
  await collectionActions.reconcileFromRemote({
    collections: states.flatMap(({ id, starred }) => {
      const current = entries[id]
      if (!starred || !current?.feedId) return []
      return [
        {
          entryId: id,
          feedId: current.feedId,
          createdAt: current.insertedAt.toISOString(),
          view: getSubscriptionByFeedId(current.feedId)?.view ?? FeedViewType.Articles,
        },
      ]
    }),
    entryIdsNotInCollections: states.filter((item) => !item.starred).map((item) => item.id),
  })
}

async function checkCopies() {
  const ids = new Set([
    ...Object.keys(useEntryStore.getState().data),
    ...Object.keys(useCollectionStore.getState().collections),
  ])
  const pending = [...ids].filter((id) => /^[1-9]\d{0,18}$/.test(id))
  while (pending.length > 0) {
    const batch = pending.splice(0, 100)
    const response = await readerFetch("/api/v1/me/sync", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ entry_ids: batch, include_states: true }),
    })
    if (!response.ok) return
    const { removed, states } = (await response.json()) as {
      removed: string[]
      states?: Snapshot[]
    }
    if (states) await refreshStates(states.filter((state) => batch.includes(state.id)))
    if (!removed.length || !removed.every((id) => batch.includes(id))) continue
    const current = getReadonlyRoute().params.entryId
    if (current && removed.includes(current)) navigateEntry({ entryId: null })
    await entryActions.deleteRemoved(removed)
    queryClient.removeQueries({
      predicate: ({ queryKey: [key, id] }) =>
        itemKeys.has(String(key)) && removed.includes(String(id)),
    })
    await queryClient.resetQueries({
      predicate: ({ queryKey: [key] }) => listKeys.has(String(key)),
    })
  }
}

export const watchReaderCopies = () => {
  let checking = false
  let again = false
  const check = () => {
    if (document.hidden || !navigator.onLine) return
    if (checking) {
      again = true
      return
    }
    again = false
    checking = true
    void checkCopies()
      .catch(() => {
        // The next reconnect, focus or scheduled sync retries unconfirmed IDs.
      })
      .finally(() => {
        checking = false
        if (again) check()
      })
  }
  check()
  window.addEventListener("online", check)
  window.addEventListener("focus", check)
  document.addEventListener("visibilitychange", check)
  const timer = window.setInterval(check, 300_000)
  return () => {
    window.removeEventListener("online", check)
    window.removeEventListener("focus", check)
    document.removeEventListener("visibilitychange", check)
    again = false
    window.clearInterval(timer)
  }
}
