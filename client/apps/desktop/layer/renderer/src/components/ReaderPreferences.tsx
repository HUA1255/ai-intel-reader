import type { ColorMode } from "@follow/hooks"
import { useThemeAtomValue } from "@follow/hooks"
import type { UISettings } from "@follow/shared/settings/interface"
import type { PropsWithChildren } from "react"
import { createContext, useEffect, useLayoutEffect, useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { useLocation } from "react-router"
import { toast } from "sonner"

import { setUISetting, useUISettingValue } from "~/atoms/settings/ui"
import { FEED_FEATURED, isReaderList } from "~/constants/app"
import { getTimelineIdByView, parseView } from "~/hooks/biz/useRouteParams"
import { useSetTheme } from "~/hooks/common/useSyncTheme"
import { readTemplates, TemplatesContext } from "~/lib/agent-templates"
import { readerFetch } from "~/lib/local-reader"

const appearanceKeys = [
  "readerFontFamily",
  "uiFontFamily",
  "contentFontSize",
  "contentLineHeight",
  "uiTextSize",
  "wideMode",
] as const
const layoutKeys = ["feedColWidth", "entryColWidth"] as const

export type ReaderSettings = {
  templates?: Record<string, unknown>
  theme?: ColorMode
  appearance?: Partial<Pick<UISettings, (typeof appearanceKeys)[number]>>
  layout?: Partial<Pick<UISettings, (typeof layoutKeys)[number]>>
  view?: string
  timeline?: string
}

export const ReaderHomeContext = createContext<{ feedId: string; timeline?: string }>({
  feedId: FEED_FEATURED,
})

export function ReaderPreferences({
  children,
  settings,
}: PropsWithChildren<{ settings: ReaderSettings }>) {
  const setTheme = useSetTheme()
  const [templates, setTemplates] = useState(() => readTemplates(settings.templates))
  const [ready, setReady] = useState(false)
  useLayoutEffect(() => {
    if (settings.theme) setTheme(settings.theme)
    const values = { ...settings.appearance, ...settings.layout }
    for (const key of [...layoutKeys, ...appearanceKeys]) {
      const value = values[key]
      if (value !== undefined) setUISetting(key, value)
    }
    setReady(true)
  }, [settings, setTheme])

  if (!ready) return null
  return (
    <TemplatesContext value={{ templates, setTemplates }}>
      <SyncPreferences initialView={settings.view} initialTimeline={settings.timeline}>
        {children}
      </SyncPreferences>
    </TemplatesContext>
  )
}

function SyncPreferences({
  children,
  initialView,
  initialTimeline,
}: PropsWithChildren<{ initialView?: string; initialTimeline?: string }>) {
  const ui = useUISettingValue()
  const theme = useThemeAtomValue()
  const { pathname } = useLocation()
  const { t } = useTranslation()
  const viewRef = useRef(initialView ?? FEED_FEATURED)
  const timelineRef = useRef(initialTimeline)
  const [, route, active] = pathname.match(/^\/timeline\/([^/]+)\/([^/]+)\//) ?? []
  const parsed = parseView(route)
  const timeline = parsed === undefined ? undefined : getTimelineIdByView(parsed)
  const layout = Object.fromEntries(layoutKeys.map((key) => [key, ui[key]]))
  const appearance = Object.fromEntries(appearanceKeys.map((key) => [key, ui[key]]))
  const previousRef = useRef({ layout, appearance, theme })
  const savingRef = useRef(Promise.resolve())
  useEffect(() => {
    const changes: ReaderSettings = {}
    if (
      active &&
      timeline &&
      (active !== viewRef.current || timeline !== timelineRef.current) &&
      (isReaderList(active) || /^[1-9]\d*$/.test(active))
    ) {
      changes.timeline = timeline
      timelineRef.current = timeline
      changes.view = active
      viewRef.current = active
    }
    if (previousRef.current.theme !== theme) changes.theme = theme
    if (layoutKeys.some((key) => previousRef.current.layout[key] !== layout[key]))
      changes.layout = layout
    if (appearanceKeys.some((key) => previousRef.current.appearance[key] !== appearance[key]))
      changes.appearance = appearance
    previousRef.current = { layout, appearance, theme }
    if (!Object.keys(changes).length) return
    savingRef.current = savingRef.current
      .then(async () => {
        const response = await readerFetch("/api/v1/me/settings", {
          method: "PATCH",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(changes),
          keepalive: true,
        })
        if (!response.ok) throw response
      })
      .catch(() => {
        toast.error(t("entry_content.network_error"))
      })
  }, [active, timeline, layout, appearance, theme, t])

  return (
    <ReaderHomeContext value={{ feedId: viewRef.current, timeline: timelineRef.current }}>
      {children}
    </ReaderHomeContext>
  )
}
