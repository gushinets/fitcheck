"use client"

import { useRef, useState } from "react"
import { FileText, Link2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import type { WebMessages } from "@/lib/i18n/web-messages"
import { WebApiError } from "@/lib/web/api"
import { BackendApiError, BackendTransportError } from "@/lib/backend/client"
import { WebsiteServerError } from "@/lib/web/server"
import { serverErrorMessage } from "@/lib/web/server-errors"
import { vacancyDraftSchema } from "@/lib/web/schemas"
import { extractDescriptionFields } from "@/lib/extraction/fields"
import type { VacancyDraft, VacancySourceMode } from "@/lib/web/types"

export function VacancySource({
  copy,
  initialDraft = null,
  onLoadUrl,
  onReview,
  onInputStarted,
}: {
  copy: WebMessages
  initialDraft?: VacancyDraft | null
  onLoadUrl: (url: string) => Promise<VacancyDraft>
  onReview: (draft: VacancyDraft) => void
  onInputStarted?: (mode: VacancySourceMode) => void
}) {
  const started = useRef(false)
  function inputStarted() {
    if (started.current) return
    started.current = true
    try { onInputStarted?.(mode) } catch { /* Observations never block input. */ }
  }
  const [mode, setMode] = useState<VacancySourceMode>(initialDraft?.sourceMode ?? "url")
  const [url, setUrl] = useState(initialDraft?.sourceUrl ?? "")
  const [title, setTitle] = useState(initialDraft?.sourceMode === "text" ? initialDraft.title : "")
  const [description, setDescription] = useState(initialDraft?.sourceMode === "text" ? initialDraft.description : "")
  const [skills, setSkills] = useState(initialDraft?.sourceMode === "text" ? initialDraft.skills.join(", ") : "")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function loadUrl(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      onReview(await onLoadUrl(url))
    } catch (reason) {
      setError(apiErrorMessage(reason, copy))
    } finally {
      setBusy(false)
    }
  }

  function reviewText(event: React.FormEvent) {
    event.preventDefault()
    const extracted = extractDescriptionFields(description)
    const manualSkills = skills.split(",").map((skill) => skill.trim()).filter(Boolean)
    const parsed = vacancyDraftSchema.safeParse({
      ...extracted,
      ...(initialDraft?.sourceMode === "text" ? initialDraft : {}),
      id: initialDraft?.id ?? crypto.randomUUID(),
      sourceMode: "text",
      title,
      description,
      skills: manualSkills.length ? manualSkills : extracted.skills,
      updatedAt: new Date().toISOString(),
    })
    if (parsed.success) onReview(parsed.data)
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
          <button key={id} type="button" onClick={() => { setMode(id); setError(null) }} aria-pressed={mode === id} className={`glass-panel flex items-center gap-3 rounded-2xl p-4 text-left text-[17px] font-semibold sm:flex-col sm:items-start sm:p-6 ${mode === id ? "ring-2 ring-primary" : "hover:ring-1 hover:ring-primary/40"}`}>
            <span className={`grid size-12 shrink-0 place-items-center rounded-xl ${mode === id ? "primary-fill" : "bg-secondary text-primary"}`}><Icon className="size-6" aria-hidden="true" /></span>{label}
          </button>
        ))}
      </div>
      <div onChangeCapture={inputStarted} className="mt-4 glass-panel rounded-3xl p-4 sm:p-8">
        {mode === "url" ? (
          <form onSubmit={loadUrl} className="space-y-5">
            <div className="space-y-1.5">
              <Label htmlFor="vacancy-url">{copy.vacancyUrl}</Label>
              <Input id="vacancy-url" type="url" required value={url} placeholder={copy.vacancyUrlPlaceholder} onChange={(event) => setUrl(event.target.value)} />
            </div>
            {error ? <div role="alert" className="rounded-xl bg-danger-muted p-4 text-sm text-danger">{error}</div> : null}
            <div className="flex flex-col gap-2 sm:flex-row">
              <Button type="submit" disabled={busy || !url.trim()} className="h-11 sm:min-w-44">{busy ? copy.loadingVacancy : copy.loadVacancy}</Button>
              {error ? <Button type="button" variant="outline" onClick={() => setMode("text")}>{copy.pasteInstead}</Button> : null}
            </div>
          </form>
        ) : (
          <form onSubmit={reviewText} className="space-y-5">
            <div className="space-y-1.5"><Label htmlFor="manual-title">{copy.vacancyTitle}</Label><Input id="manual-title" required value={title} onChange={(event) => setTitle(event.target.value)} /></div>
            <div className="space-y-1.5"><Label htmlFor="manual-description">{copy.vacancyDescription}</Label><textarea id="manual-description" required value={description} onChange={(event) => setDescription(event.target.value)} className="min-h-56 w-full field-surface rounded-xl px-3 py-2 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50" /></div>
            <div className="space-y-1.5"><Label htmlFor="manual-skills">{copy.vacancySkills}</Label><Input id="manual-skills" value={skills} onChange={(event) => setSkills(event.target.value)} /></div>
            <Button type="submit" disabled={!title.trim() || !description.trim()} className="h-11 sm:min-w-44">{copy.reviewVacancy}</Button>
          </form>
        )}
      </div>
    </section>
  )
}

function apiErrorMessage(error: unknown, copy: WebMessages) {
  if (error instanceof BackendApiError || error instanceof BackendTransportError || error instanceof WebsiteServerError) return serverErrorMessage(error, copy.language === "Язык" ? "ru" : "en")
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
