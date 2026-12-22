import { ReaderDashboard } from "~/modules/settings/tabs/reader-dashboard"
import { SettingsTitle } from "~/modules/settings/title"
import { defineSettingPageData } from "~/modules/settings/utils"

export const handle = defineSettingPageData({
  icon: "i-mgc-grid-2-cute-re",
  name: "titles.dashboard",
  priority: (1000 << 2) + 21,
  hideIf: () => import.meta.env.VITE_FOLO_BASELINE === "1",
  viewportClassName: "max-sm:px-3 [&>div]:!block",
})

export function Component() {
  return (
    <>
      <SettingsTitle />
      <ReaderDashboard />
    </>
  )
}
