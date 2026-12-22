import { useEntryStore } from "@follow/store/entry/store"
import { useQuery } from "@tanstack/react-query"
import { useIntersectionObserver } from "usehooks-ts"

import { readerFetch } from "./local-reader"
import { queryClient } from "./query-client"

export const isReaderPhoto = (type?: string, url?: string) =>
  import.meta.env.VITE_FOLO_BASELINE !== "1" && type === "photo" && !!url && /^https?:/i.test(url)

export const useReaderPhoto = (url: string | undefined, entryId: string, preview = false) => {
  const { ref, isIntersecting } = useIntersectionObserver({
    freezeOnceVisible: true,
    rootMargin: "200px",
  })
  const image = useQuery(
    {
      queryKey: ["reader-image", url],
      enabled: !!url && (preview || isIntersecting),
      retry: false,
      gcTime: 30_000,
      queryFn: async () => {
        // Gallery views can render outside the article's context.
        const id =
          entryId ||
          Object.values(useEntryStore.getState().data).find((item) =>
            item?.media?.some((photo) => photo.url === url),
          )?.id
        if (!id) throw new Error("Missing image entry")
        const result = await readerFetch(`/api/v1/items/${id}/image`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(url),
        })
        if (!result.ok) throw new Error("Reader image unavailable")
        const data: string = await result.json()
        if (!data.startsWith("data:image/")) throw new Error("Invalid reader image")
        return data
      },
    },
    queryClient,
  )
  // Keep the observer mounted when a previous instance failed before we entered the viewport.
  return {
    ref,
    src: image.data,
    failed: !image.data && image.isError && image.isFetchedAfterMount,
    retry: image.refetch,
  }
}
