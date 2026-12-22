import { env } from "@follow/shared/env.desktop"
import { trackApiConnection } from "@follow/utils/api-connection"
import { FollowClient } from "@follow-app/client-sdk"

import { setApiUnreachable } from "~/atoms/api-connection"

import { localFoloFetch, readerFetch } from "./local-reader"

export const followClient = new FollowClient({
  timeout: 60_000,
  baseURL: env.VITE_API_URL,
  fetch: import.meta.env.VITE_FOLO_BASELINE === "1" ? fetch.bind(window) : localFoloFetch,
})

export const followApi = followClient.api

const probeApiReachability = async () => {
  await readerFetch("/api/v1/me", { signal: AbortSignal.timeout(10_000) })
  return true
}

const apiRecoveredListeners = new Set<() => void>()

/** Called when the API answers again after it could not be reached. */
export const onApiRecovered = (listener: () => void) => {
  apiRecoveredListeners.add(listener)
  return () => {
    apiRecoveredListeners.delete(listener)
  }
}

trackApiConnection(followClient, {
  probe: probeApiReachability,
  onUnreachable: () => setApiUnreachable(true),
  onRecovered: () => {
    setApiUnreachable(false)
    for (const listener of apiRecoveredListeners) {
      try {
        listener()
      } catch (error) {
        console.error("[api-connection] recovery listener threw", error)
      }
    }
  },
})
