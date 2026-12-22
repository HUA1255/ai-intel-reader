import type { TFunction } from "i18next"

const providerErrors = {
  provider_auth: "reader.ai_provider_auth",
  provider_access: "reader.ai_provider_access",
  provider_quota: "reader.ai_provider_quota",
  provider_network: "reader.ai_provider_network",
  provider_error: "reader.ai_provider_error",
  invalid_result: "reader.ai_invalid_result",
  timeout: "reader.ai_timeout",
} as const

function messageKey(status: number, code: string | null, retryAt?: Date) {
  if (code === "article_fetch") return "reader.ai_brief_unavailable"
  if (status === 429) {
    if (code === "daily_limit") return "reader.ai_daily_limit"
    if (!retryAt) return "reader.ai_quota"
    return code === "provider_limit" ? "reader.ai_provider_limit" : "reader.ai_limit"
  }
  if (status === 504) return "reader.ai_timeout"
  if (status === 413) return "reader.ai_too_long"
  if (status === 403 || status === 422) return "reader.ai_brief_unavailable"
  if (status === 409) return "reader.ai_check_article"
  if (code && Object.hasOwn(providerErrors, code)) {
    return providerErrors[code as keyof typeof providerErrors]
  }
  return "reader.ai_error"
}

// Only localize known codes. Never forward provider response text to the UI.
export class ReaderAIError extends Error {
  readonly key: ReturnType<typeof messageKey>
  readonly retryAt?: Date

  constructor(response: Response) {
    super("Reader AI request failed")
    const wait = Number(response.headers.get("Retry-After"))
    if (response.status === 429 && Number.isFinite(wait) && wait > 0) {
      this.retryAt = new Date(Date.now() + wait * 1000)
    }
    this.key = messageKey(response.status, response.headers.get("X-Reader-Error"), this.retryAt)
  }
}

export function formatReaderAIError(error: unknown, t: TFunction<"app">) {
  return error instanceof ReaderAIError
    ? t(error.key, { time: error.retryAt?.toLocaleString() })
    : t("reader.ai_error")
}
