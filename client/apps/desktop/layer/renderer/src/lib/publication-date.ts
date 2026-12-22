import type { EntryModel } from "@follow/store/entry/types"

export function publicationDate({
  publishedAt,
  settings,
}: Pick<EntryModel, "publishedAt" | "settings">) {
  return settings && "publicationDateMissing" in settings && settings.publicationDateMissing
    ? null
    : publishedAt
}
