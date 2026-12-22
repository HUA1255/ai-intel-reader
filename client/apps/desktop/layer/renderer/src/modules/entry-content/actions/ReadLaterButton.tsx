import { ActionButton } from "@follow/components/ui/button/action-button.js"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useTranslation } from "react-i18next"
import { toast } from "sonner"

import { FEED_LATER } from "~/constants/app"
import { readLaterState } from "~/lib/local-reader"

export function ReadLaterButton({ entryId }: { entryId: string }) {
  const { t } = useTranslation()
  const client = useQueryClient()
  const key = ["entry", entryId, FEED_LATER]
  const state = useQuery({
    queryKey: key,
    queryFn: () => readLaterState(entryId),
    staleTime: 0,
    retry: false,
  })

  const toggle = async () => {
    if (state.data === undefined) {
      await state.refetch()
      return
    }
    try {
      const saved = await readLaterState(entryId, !state.data)
      await client.cancelQueries({ queryKey: key })
      client.setQueryData(key, saved)
      await client.invalidateQueries({ queryKey: ["entries", FEED_LATER] })
    } catch {
      toast.error(t("reader.later_failed"))
    }
  }

  return (
    <ActionButton
      active={state.data}
      aria-pressed={state.data}
      disabled={state.isPending}
      tooltip={
        state.isError && state.data === undefined
          ? t("reader.later_retry")
          : state.data
            ? t("reader.later_remove")
            : t("reader.later_add")
      }
      icon={<i className="i-mgc-time-cute-re" />}
      onClick={toggle}
    />
  )
}
