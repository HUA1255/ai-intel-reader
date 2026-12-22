import type { ColorMode } from "@follow/hooks"
import { internal_useSetTheme, useSyncThemeWebApp } from "@follow/hooks"
import { IN_ELECTRON } from "@follow/shared/constants"
import { useCallback, useLayoutEffect } from "react"

import { ipcServices } from "~/lib/client"

const useSyncThemeElectron = () => {
  // Native appearance notifications can lag a renderer setting change.
  // Reflect the same theme atom used by article styles on the document immediately.
  useSyncThemeWebApp()
  const setTheme = internal_useSetTheme()
  useLayoutEffect(() => {
    let isMounted = true
    ipcServices?.setting.getAppearance().then((appearance) => {
      if (!isMounted) return
      setTheme(appearance)
    })
    return () => {
      isMounted = false
    }
  }, [setTheme])
}

export const useSyncTheme = IN_ELECTRON ? useSyncThemeElectron : useSyncThemeWebApp

export const useSetTheme = () => {
  const setTheme = internal_useSetTheme()
  return useCallback(
    (colorMode: ColorMode) => {
      setTheme(colorMode)

      if (IN_ELECTRON) {
        ipcServices?.setting.setAppearance(colorMode)
      }
    },
    [setTheme],
  )
}
