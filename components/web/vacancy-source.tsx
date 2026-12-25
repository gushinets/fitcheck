"use client"

import { useRef, useState } from "react"
import { FileText, Link2, LoaderCircle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import type { WebMessages } from "@/lib/i18n/web-messages"
import { WebApiError } from "@/lib/web/api"
import { BackendApiError, BackendTransportError } from "@/lib/backend/client"
import { WebsiteServerError } from "@/lib/web/server"
import { serverErrorMessage } from "@/lib/web/server-errors"
import type { VacancyDraft, VacancySourceMode } from "@/lib/web/types"

export function VacancySource({
  copy,
  initialDraft = null,
  onLoadUrl,
  onLoadText,
  onReview,
  onInputStarted,
}: {
  copy: WebMessages
  initialDraft?: VacancyDraft | null
  onLoadUrl: (url: string) => Promise<VacancyDraft>
  onLoadText: (text: string) => Promise<VacancyDraft>
  onReview: (draft: VacancyDraft) => void | Promise<void>
  onInputStarted?: (mode: VacancySourceMode) => void
}) {
  const pendingReview = useRef<{ mode: VacancySourceMode; input: string; draft: VacancyDraft } | null>(null)
  const started = useRef(false)
  function inputStarted() {
    if (started.current) return
    started.current = true
    try { onInputStarted?.(mode) } catch { /* Observations never block input. */ }
  }
  const [mode, setMode] = useState<VacancySourceMode>(initialDraft?.sourceMode ?? "url")
  const [url, setUrl] = useState(initialDraft?.sourceUrl ?? "")
  const [description, setDescription] = useState(initialDraft?.sourceMode === "text" ? (initialDraft.rawSource ?? initialDraft.description) : "")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function prepareAndReview(sourceMode: VacancySourceMode, input: string, prepare: () => Promise<VacancyDraft>) {
    let pending = pendingReview.current
    if (!pending || pending.mode !== sourceMode || pending.input !== input) {
      pending = { mode: sourceMode, input, draft: await prepare() }
      pendingReview.current = pending
    }
    // Keep a successful extraction until persistence succeeds. A retry must
    // save this draft again rather than spend another extraction request.
    await onReview(pending.draft)
    pendingReview.current = null
  }

  async function loadUrl(event: React.FormEvent) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await prepareAndReview("url", url, () => onLoadUrl(url))
    } catch (reason) {
      setError(apiErrorMessage(reason, copy))
    } finally {
      setBusy(false)
    }
  }

  async function reviewText(event: React.FormEvent) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      // Returning without changing the source keeps all review corrections.
      if (initialDraft?.sourceMode === "text" && description === (initialDraft.rawSource ?? initialDraft.description)) {
        await onReview(initialDraft)
      } else {
        await prepareAndReview("text", description, async () => ({
          ...await onLoadText(description), sourceMode: "text", rawSource: description,
        }))
      }
    } catch (reason) {
      setError(apiErrorMessage(reason, copy, "extraction"))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="mx-auto max-w-4xl">
      <div className="text-center">
        <p className="text-xs font-semibold uppercase tracking-[0.12em] text-primary">{copy.newAnalysis}</p>
        <h1 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">{copy.chooseVacancyTitle}</h1>
        <p className="mx-auto mt-3 max-w-2xl text-muted-foreground">{copy.chooseVacancyDescription}</p>
      </div>
      <div className="mt-8 grid grid-cols-1 gap-3 sm:grid-cols-2">
        {([
          { id: "url" as const, label: copy.fromUrl, icon: Link2 },
          { id: "text" as const, label: copy.pasteText, icon: FileText },
        ]).map(({ id, label, icon: Icon }) => (
          <button key={id} type="button" disabled={busy} onClick={() => { setMode(id); setError(null) }} aria-pressed={mode === id} className={`glass-panel flex items-center gap-3 rounded-2xl p-4 text-left text-[17px] font-semibold sm:flex-col sm:items-start sm:p-6 ${mode === id ? "ring-2 ring-primary" : "hover:ring-1 hover:ring-primary/40"}`}>
            <span className={`grid size-12 shrink-0 place-items-center rounded-xl ${mode === id ? "primary-fill" : "bg-secondary text-primary"}`}><Icon className="size-6" aria-hidden="true" /></span>{label}
          </button>
        ))}
      </div>
      <div onChangeCapture={inputStarted} className="mt-4 glass-panel rounded-3xl p-4 sm:p-8">
        {mode === "url" ? (
          <form onSubmit={loadUrl} className="space-y-5">
            <div className="space-y-1.5">
              <Label htmlFor="vacancy-url">{copy.vacancyUrl}</Label>
              <Input id="vacancy-url" type="url" required disabled={busy} value={url} placeholder={copy.vacancyUrlPlaceholder} onChange={(event) => setUrl(event.target.value)} />
            </div>
            {error ? <div role="alert" className="error-notice text-sm">{error}</div> : null}
            <div className="flex flex-col gap-2 sm:flex-row">
              <Button type="submit" disabled={busy || !url.trim()} className="h-11 sm:min-w-44">{busy ? copy.loadingVacancy : copy.loadVacancy}</Button>
              {error ? <Button type="button" variant="outline" onClick={() => { setMode("text"); setError(null) }}>{copy.pasteInstead}</Button> : null}
            </div>
          </form>
        ) : (
          <form onSubmit={reviewText} aria-busy={busy} className="space-y-5">
            <div className="space-y-1.5"><Label htmlFor="manual-description">{copy.vacancyDescription}</Label><textarea id="manual-description" required maxLength={20_000} disabled={busy} value={description} onChange={(event) => setDescription(event.target.value)} className="min-h-56 w-full field-surface rounded-xl px-3 py-2 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50" /></div>
            <p className="text-sm text-muted-foreground">{copy.parseTextHint}</p>
            {error ? <div role="alert" className="error-notice text-sm">{error}</div> : null}
            <Button type="submit" disabled={busy || !description.trim()} className="h-11 sm:min-w-44">{busy ? <LoaderCircle aria-hidden="true" className="size-4 animate-spin" /> : null}{busy ? copy.parsingText : error ? copy.retry : copy.parseText}</Button>
          </form>
        )}
      </div>
    </section>
  )
}

function apiErrorMessage(error: unknown, copy: WebMessages, operation: "analysis" | "extraction" = "analysis") {
  if (error instanceof BackendApiError || error instanceof BackendTransportError || error instanceof WebsiteServerError) return serverErrorMessage(error, copy.language === "Язык" ? "ru" : "en", operation)
  if (!(error instanceof WebApiError)) return copy.fetchFailed
  const messages: Partial<Record<WebApiError["code"], string>> = {
    invalid_request: copy.invalidRequest,
    request_too_large: copy.requestTooLarge,
    blocked_address: copy.blockedAddress,
    redirect_limit: copy.redirectLimit,
    unsupported_content: copy.unsupportedContent,
    response_too_large: copy.responseTooLarge,
    timeout: copy.timeout,
    fetch_failed: copy.fetchFailed,
    extraction_insufficient: copy.extractionInsufficient,
    network_error: copy.networkError,
    invalid_response: copy.invalidResponse,
  }
  return messages[error.code] ?? copy.fetchFailed
}
