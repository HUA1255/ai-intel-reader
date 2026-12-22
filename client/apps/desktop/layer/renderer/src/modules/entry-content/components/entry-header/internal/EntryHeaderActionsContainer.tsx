import clsx from "clsx"
import { memo } from "react"

import { useRouteParams } from "~/hooks/biz/useRouteParams"

import { AgentCopy } from "../../../actions/AgentCopy"
import { EntryHeaderActions } from "../../../actions/header-actions"
import { MoreActions } from "../../../actions/more-actions"
import { ReaderAIButton } from "../../../actions/ReaderAI"
import { ReadLaterButton } from "../../../actions/ReadLaterButton"
import { useEntryHeaderContext } from "./context"

function EntryHeaderActionsContainerImpl({ isSmallWidth }: { isSmallWidth?: boolean }) {
  const { entryId } = useEntryHeaderContext()
  const { view } = useRouteParams()

  return (
    <div className={clsx("relative flex shrink-0 items-center justify-end gap-2")}>
      {!isSmallWidth && <EntryHeaderActions entryId={entryId} view={view} />}
      <AgentCopy key={`copy-${entryId}`} entryId={entryId} />
      <ReadLaterButton key={entryId} entryId={entryId} />
      {import.meta.env.VITE_FOLO_BASELINE !== "1" && <ReaderAIButton entryId={entryId} />}
      <MoreActions entryId={entryId} view={view} showMainAction={isSmallWidth} />
    </div>
  )
}

export const EntryHeaderActionsContainer = memo(EntryHeaderActionsContainerImpl)
