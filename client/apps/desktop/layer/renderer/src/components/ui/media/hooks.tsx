import { isMobile } from "@follow/components/hooks/useMobile.js"
import { use, useCallback } from "react"
import { useTranslation } from "react-i18next"

import { isReaderPhoto } from "~/lib/reader-image"
import { EntryInfoContext } from "~/modules/renderer/context"

import { PlainModal } from "../modal/stacked/custom-modal"
import { useModalStack } from "../modal/stacked/hooks"
import { MediaContainerWidthContext } from "./MediaContainerWidthContext"
import type { PreviewMediaProps } from "./PreviewMediaContent"
import { PreviewMediaContent } from "./PreviewMediaContent"

export const usePreviewMedia = (children?: React.ReactNode) => {
  const { present } = useModalStack()
  const { entryId } = use(EntryInfoContext)
  const { t } = useTranslation()
  return useCallback(
    (media?: PreviewMediaProps[], initialIndex = 0) => {
      if (!media || media.length === 0) {
        return
      }
      const selected = media[initialIndex]
      if (!selected) return
      if (
        isMobile() &&
        !isReaderPhoto(selected.type, selected.url) &&
        !selected.url.startsWith("data:")
      ) {
        window.open(selected.url)
        return
      }
      present({
        content: () => (
          <PreviewMediaContent initialIndex={initialIndex} media={media} entryId={entryId}>
            {children}
          </PreviewMediaContent>
        ),
        autoFocus: false,
        title: t("media.preview_title"),
        overlay: false,
        overlayOptions: {
          blur: false,
          className: "bg-transparent",
        },
        CustomModalComponent: PlainModal,
        clickOutsideToDismiss: false,
      })
    },
    [children, entryId, present, t],
  )
}

export const useMediaContainerWidth = () => {
  return use(MediaContainerWidthContext)
}
