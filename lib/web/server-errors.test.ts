import { describe, expect, it } from "vitest"
import { BackendApiError } from "@/lib/backend/client"
import { WebsiteServerError } from "./server"
import { serverErrorMessage } from "./server-errors"

describe.each(["en", "ru"] as const)("quota messages (%s)", locale => {
  it.each(["backend", "website"] as const)("distinguishes extraction from Fit Score (%s)", kind => {
    const error = kind === "backend"
      ? new BackendApiError(429, "quota_exceeded", "Quota", undefined, [])
      : new WebsiteServerError("quota_exceeded")
    const extraction = serverErrorMessage(error, locale, "extraction")
    expect(extraction).toBe(locale === "ru"
      ? "Лимит разбора текста исчерпан. Попробуйте позже."
      : "Your text extraction limit is reached. Try again later.")
    const analysis = serverErrorMessage(error, locale)
    expect(analysis).toContain(locale === "ru" ? "Лимит анализов исчерпан" : "Your analysis limit is reached")
    expect(extraction).not.toBe(analysis)
  })
})
