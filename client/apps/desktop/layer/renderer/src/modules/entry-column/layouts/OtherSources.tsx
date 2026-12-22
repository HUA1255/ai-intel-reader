import { stopPropagation } from "@follow/utils"
import { useQuery } from "@tanstack/react-query"
import { useTranslation } from "react-i18next"

import { useNavigateEntry } from "~/hooks/biz/useNavigateEntry"
import type { Alternative } from "~/lib/local-reader"
import { alternativesKey } from "~/lib/local-reader"
import { useTopicAction } from "~/lib/topics"

export function OtherSources({ entryId }: { entryId: string }) {
  const { t } = useTranslation()
  const navigate = useNavigateEntry()
  const action = useTopicAction()
  const { data } = useQuery<Alternative[]>({
    queryKey: alternativesKey(entryId),
    enabled: false,
  })
  if (!data?.length) return null
  return (
    <details onClick={stopPropagation} className="mx-4 mb-2 text-xs text-text-secondary">
      <summary className="cursor-pointer py-1 text-accent">
        {t("reader.other_sources")} · {data.length}
      </summary>
      {data.map((other) => (
        <button
          type="button"
          className="block w-full truncate rounded-md py-1 text-left hover:text-accent"
          key={other.id}
          title={other.url}
          onClick={() => navigate({ entryId: other.id })}
        >
          {other.source} · {other.title}
        </button>
      ))}
      <button
        type="button"
        className="py-1 hover:text-accent"
        disabled={action.isPending}
        onClick={() => action.mutate({ path: `feedback/${entryId}`, body: { separate: true } })}
      >
        {t("reader.ungroup")}
      </button>
    </details>
  )
}
