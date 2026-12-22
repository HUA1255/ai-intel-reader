import { transactionQueue } from "@follow/store/sync/transaction-queue"
import { t } from "i18next"

import { isReaderTimeline } from "~/constants/app"
import { onApiRecovered } from "~/lib/api-client"
import { toastFetchError } from "~/lib/error-parser"
import { queryClient } from "~/lib/query-client"

const roots = new Set(["entries", "entry", "subscription", "unread"])

export const initSyncTriggers = () => {
  let pending: ReturnType<typeof setTimeout>
  const refresh = () => {
    if (document.hidden) return
    clearTimeout(pending)
    pending = setTimeout(() => {
      void queryClient.invalidateQueries({
        predicate: ({ queryKey, state }) => {
          // Keep a successful reading session in order until an explicit refresh.
          if (queryKey[0] === "entries" && isReaderTimeline(String(queryKey[1]))) {
            return state.status !== "success"
          }
          return roots.has(String(queryKey[0]))
        },
      })
    }, 100)
  }
  window.addEventListener("online", refresh)
  window.addEventListener("focus", refresh)
  document.addEventListener("visibilitychange", refresh)
  onApiRecovered(() => {
    transactionQueue.resume()
    refresh()
  })

  // The change was shown as done, so undoing it without a word would look like a glitch.
  transactionQueue.onFailure(({ error }) => {
    toastFetchError(error instanceof Error ? error : new Error(String(error)), {
      title: t("common:sync.change_rejected"),
    })
  })
}
