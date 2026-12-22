import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useTranslation } from "react-i18next"
import { toast } from "sonner"

import { FEED_FEATURED, topicId } from "~/constants/app"

import { readerFetch } from "./local-reader"

interface TopicState {
  interests: string[]
  rating: "more" | "less" | "neutral"
  separate: boolean
  topics: {
    id: number
    name: string
    keywords: string[]
    following: boolean
    included: boolean
  }[]
}

export function useTopics(entryId?: string, enabled = true) {
  return useQuery({
    queryKey: ["reader-topics", entryId],
    enabled,
    staleTime: 0,
    queryFn: async (): Promise<TopicState> => {
      const response = await readerFetch(
        `/api/v1/me/topics${entryId ? `?entry_id=${encodeURIComponent(entryId)}` : ""}`,
      )
      if (!response.ok) throw response
      return response.json()
    },
  })
}

export function useTopicAction() {
  const client = useQueryClient()
  const { t } = useTranslation()
  return useMutation({
    mutationFn: async ({ path, body }: { path: string; body: object }) => {
      const response = await readerFetch(`/api/v1/me/${path}`, {
        method: path === "topics" ? "POST" : "PATCH",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body),
      })
      if (!response.ok) throw response
    },
    onError: () => toast.error(t("reader.topic_error")),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["reader-topics"] }),
        client.invalidateQueries({
          refetchType: "all",
          predicate: ({ queryKey: [scope, id] }) =>
            scope === "entries" &&
            typeof id === "string" &&
            (id === FEED_FEATURED || !!topicId(id)),
        }),
      ])
    },
  })
}
