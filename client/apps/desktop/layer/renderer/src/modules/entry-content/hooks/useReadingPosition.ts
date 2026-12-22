import { skipToken, useQuery } from "@tanstack/react-query"
import { useEffect } from "react"
import { useTranslation } from "react-i18next"
import { toast } from "sonner"

import { positionKey, readerFetch } from "~/lib/local-reader"
import { queryClient } from "~/lib/query-client"

export function useReadingPosition(entryId: string, viewport: HTMLElement | null, ready: boolean) {
  const { t } = useTranslation()
  const { data: saved } = useQuery<number>({ queryKey: positionKey(entryId), queryFn: skipToken })
  const loaded = saved !== undefined

  useEffect(() => {
    if (!viewport || !loaded || !ready) return
    const key = positionKey(entryId)
    const initial = queryClient.getQueryData<number>(key) ?? 0
    let top = initial
    let timer: number | undefined
    const flush = () => {
      if (timer === undefined) return
      window.clearTimeout(timer)
      timer = undefined
      queryClient.setQueryData(key, top)
      void readerFetch(`/api/v1/me/items/${entryId}`, {
        method: "PATCH",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ position: top }),
        keepalive: true,
      })
        .then((response) => {
          if (!response.ok) throw response
        })
        .catch(() => toast.error(t("entry_content.network_error")))
    }

    // Content can mount after the viewport. Stop restoring as soon as the reader moves.
    const restore = () => {
      viewport.scrollTop = initial
      top = Math.round(viewport.scrollTop)
      if (top >= initial) observer.disconnect()
    }
    const observer = new ResizeObserver(restore)
    if (viewport.firstElementChild) observer.observe(viewport.firstElementChild)
    restore()

    const onScroll = () => {
      const next = Math.max(0, Math.round(viewport.scrollTop))
      if (next === top) return
      observer.disconnect()
      top = next
      window.clearTimeout(timer)
      timer = window.setTimeout(flush, 250)
    }
    viewport.addEventListener("scroll", onScroll)
    window.addEventListener("pagehide", flush)
    return () => {
      observer.disconnect()
      viewport.removeEventListener("scroll", onScroll)
      window.removeEventListener("pagehide", flush)
      flush()
    }
  }, [entryId, loaded, ready, t, viewport])
}
