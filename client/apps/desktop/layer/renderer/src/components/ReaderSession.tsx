import { fetchSessionUser } from "@follow/store/user/hooks"
import type { PropsWithChildren } from "react"
import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"

import { watchReaderCopies } from "~/initialize/reader-copies"
import { readerFetch, sessionExpired } from "~/lib/local-reader"

import type { ReaderSettings } from "./ReaderPreferences"
import { ReaderPreferences } from "./ReaderPreferences"

export function ReaderSession({ children }: PropsWithChildren) {
  const { t } = useTranslation("common")
  const [settings, setSettings] = useState<ReaderSettings>({})
  const [state, setState] = useState<"pending" | "login" | "ready" | "error">("pending")
  useEffect(() => {
    const expired = () => setState("login")
    window.addEventListener(sessionExpired, expired)
    void fetchSessionUser()
      .then((session) => {
        if (session?.user)
          setSettings((session.user as { settings?: ReaderSettings }).settings ?? {})
        setState(session?.user ? "ready" : "login")
      })
      .catch(() => setState("error"))
    return () => window.removeEventListener(sessionExpired, expired)
  }, [])

  useEffect(() => {
    if (state === "ready" && import.meta.env.VITE_FOLO_BASELINE !== "1") return watchReaderCopies()
  }, [state])

  if (state === "ready")
    return import.meta.env.VITE_FOLO_BASELINE === "1" ? (
      children
    ) : (
      <ReaderPreferences settings={settings}>{children}</ReaderPreferences>
    )
  if (state === "pending") return null

  return (
    <main className="flex h-screen items-center justify-center bg-background text-text">
      <form
        className="flex w-80 flex-col gap-4"
        onSubmit={async (event) => {
          event.preventDefault()
          const token = String(new FormData(event.currentTarget).get("token") ?? "").trim()
          try {
            const response = await readerFetch("/api/v1/me", {}, token)
            if (!response.ok || !(await fetchSessionUser())?.user)
              throw new Error("Reader session unavailable")
            setSettings((await response.json()).settings)
            setState("ready")
          } catch {
            setState("error")
          }
        }}
      >
        <h1 className="text-xl font-semibold">{t("reader.title")}</h1>
        <label className="flex flex-col gap-2 text-sm">
          {t("reader.token")}
          <input
            className="rounded-lg bg-fill-secondary p-3"
            name="token"
            type="password"
            required
            autoComplete="current-password"
          />
        </label>
        {state === "error" && (
          <p className="text-sm text-red" role="alert">
            {t("reader.error")}
          </p>
        )}
        <button className="rounded-lg bg-accent p-3 font-medium text-white" type="submit">
          {t("reader.enter")}
        </button>
      </form>
    </main>
  )
}
