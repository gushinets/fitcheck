"use client"

import { useId } from "react"
import { ArrowRight, Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import type { WebMessages } from "@/lib/i18n/web-messages"
import type { Locale } from "@/lib/types"
import type { HistoryFilters, WebHistoryEntry } from "@/lib/web/types"

export function HistoryView({
  entries,
  threshold = 70,
  suitableCount,
  unavailable = false,
  locale,
  copy,
  onOpen,
  onClear,
  onMore,
  onStatus,
  onFilter,
  onReanalyze,
  filters = { applicationStatus: "", verdict: "" },
  busy = false,
}: {
  entries: WebHistoryEntry[]
  threshold?: number
  suitableCount?: number
  unavailable?: boolean
  locale: Locale
  copy: WebMessages
  onOpen: (entry: WebHistoryEntry) => void
  onClear: () => void
  onMore?: () => void
  onStatus?: (entry: WebHistoryEntry, status: NonNullable<WebHistoryEntry["applicationStatus"]>) => void
  onFilter?: (filters: HistoryFilters) => void
  onReanalyze?: (entry: WebHistoryEntry) => void
  filters?: HistoryFilters
  busy?: boolean
}) {
  const descriptionPrefix = useId()
  const filtered = Boolean(filters.applicationStatus || filters.verdict)
  return (
    <section>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div><p className="text-xs font-semibold uppercase tracking-[0.12em] text-primary">{copy.history}</p><h1 className="mt-3 text-3xl font-semibold tracking-tight">{copy.historyTitle}</h1><p className="mt-2 text-muted-foreground">{copy.historyDescription}</p></div>
        {entries.length ? <Button variant="outline" disabled={busy} onClick={onClear}><Trash2 className="size-4" aria-hidden="true" />{copy.clearHistory}</Button> : null}
      </div>
      {suitableCount !== undefined ? <p className="mt-4 text-sm text-muted-foreground">{locale === "ru" ? `Подходит: ${suitableCount} · Текущий порог: ${threshold}` : `Suitable: ${suitableCount} · Current threshold: ${threshold}`}</p> : null}
      {onFilter ? <div className="mt-4 flex flex-wrap items-center gap-3">
        <select disabled={busy} aria-label={copy.historyVerdictFilter} className="max-w-full field-surface p-2 text-sm" value={filters.verdict} onChange={event => onFilter({ ...filters, verdict: event.target.value as HistoryFilters["verdict"] })}><option value="">{copy.historyAllVerdicts}</option><option value="GO">{copy.go}</option><option value="NO_GO">{copy.noGo}</option></select>
        <select disabled={busy} aria-label={locale === "ru" ? "Фильтр по статусу отклика" : "Filter application status"} className="max-w-full field-surface p-2 text-sm" value={filters.applicationStatus} onChange={event => onFilter({ ...filters, applicationStatus: event.target.value as HistoryFilters["applicationStatus"] })}><option value="">{locale === "ru" ? "Все статусы" : "All statuses"}</option>{applicationStatuses.map(status => <option key={status} value={status}>{statusLabel(status, locale)}</option>)}</select>
        {filtered ? <Button variant="outline" disabled={busy} onClick={() => onFilter({ applicationStatus: "", verdict: "" })}>{copy.historyResetFilters}</Button> : null}
      </div> : null}
      {busy ? <p role="status" className="mt-3 text-sm text-muted-foreground">{copy.loading}</p> : null}
      {!entries.length ? (
        <div className="glass-panel mt-8 rounded-3xl p-8 text-center text-muted-foreground sm:p-12">
          {unavailable
            ? (busy ? copy.loading : locale === "ru" ? "Не удалось обновить историю." : "Could not refresh history.")
            : filtered ? copy.historyNoMatches : copy.noHistory}
        </div>
      ) : (
        <div className="glass-panel mt-8 divide-y divide-border rounded-3xl p-2 sm:p-4">
          {entries.map((entry) => {
            const verdictId = `${descriptionPrefix}-${entry.id}-verdict`
            const currentVerdictId = `${verdictId}-current`
            const differs = (entry.analysis.score >= threshold) !== (entry.analysis.status === "GO")
            return (
              <article key={entry.id} className="grid min-w-0 gap-3 py-3 first:pt-0 last:pb-0 md:grid-cols-[minmax(0,1fr)_minmax(0,15rem)] md:items-start lg:grid-cols-[minmax(0,1fr)_minmax(0,18rem)]">
                <button
                  type="button"
                  onClick={() => onOpen(entry)}
                  aria-describedby={differs ? `${verdictId}-original ${verdictId} ${currentVerdictId}` : verdictId}
                  aria-label={`${entry.job.title}, ${entry.analysis.score} ${copy.outOf100}`}
                  className="group flex w-full min-w-0 items-start gap-3 rounded-2xl p-3 text-left transition-colors hover:bg-secondary sm:gap-4 sm:p-4"
                >
                  <span className={`grid size-14 shrink-0 place-items-center rounded-xl text-xl font-bold tabular-nums ${entry.analysis.status === "GO" ? "bg-success-muted text-success" : "bg-danger-muted text-danger"}`}>{entry.analysis.score}</span>
                  <div className="min-w-0 flex-1">
                    <h2 className="font-semibold">{entry.job.title}</h2>
                    <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                      <span>{new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(new Date(entry.createdAt))}</span>
                      <span id={verdictId} className={entry.analysis.status === "GO" ? "font-semibold text-success" : "font-semibold text-danger"}>{entry.analysis.status === "GO" ? copy.go : copy.noGo}</span>
                      {differs ? <>
                        <span id={`${verdictId}-original`}>{locale === "ru" ? "Вердикт на дату анализа" : "Verdict at analysis time"}{entry.analysis.verdictThreshold !== undefined ? ` (${entry.analysis.verdictThreshold})` : ""}</span>
                        <span id={currentVerdictId} className="font-semibold">{entry.analysis.score >= threshold
                          ? (locale === "ru" ? `Подходит по текущему порогу ${threshold}` : `Meets current threshold ${threshold}`)
                          : (locale === "ru" ? `Ниже текущего порога ${threshold}` : `Below current threshold ${threshold}`)}</span>
                      </> : null}
                    </div>
                    <p className="mt-2 line-clamp-2 text-sm leading-6 text-muted-foreground">{entry.analysis.summary}</p>
                  </div>
                  <ArrowRight className="mt-2 size-4 shrink-0 text-primary transition group-hover:translate-x-1" aria-hidden="true" />
                </button>
                <div className="min-w-0 space-y-3 px-3 pb-3 sm:px-4 md:py-4">
                  {entry.job.url && /^https?:\/\//i.test(entry.job.url) ? (
                    <a className="block text-sm text-primary underline" href={entry.job.url} target="_blank" rel="noopener noreferrer">{copy.vacancyUrl}</a>
                  ) : null}
                  <p className="text-sm text-muted-foreground">{entry.profileRevision ? `${copy.profileVersion}: v${entry.profileRevision}` : copy.profileVersionUnknown}</p>
                  {entry.profileChanged === true ? <>
                    <p className="w-fit rounded-lg bg-warning-muted px-2 py-1 text-sm text-warning-foreground">{copy.profileChanged}</p>
                    {onReanalyze ? <Button type="button" variant="outline" className="h-auto min-h-9 w-full text-left" onClick={() => onReanalyze(entry)}>{copy.reanalyzeCurrentProfile}</Button> : null}
                  </> : null}
                  {onStatus ? (
                    <select disabled={busy} className="field-surface w-full min-w-0 p-2 text-sm" aria-label={`${locale === "ru" ? "Статус отклика" : "Application status"}: ${entry.job.title}`} value={entry.applicationStatus ?? "not_applied"} onChange={event => onStatus(entry, event.target.value as NonNullable<WebHistoryEntry["applicationStatus"]>)}>
                      {applicationStatuses.map(status => <option key={status} value={status}>{statusLabel(status, locale)}</option>)}
                    </select>
                  ) : null}
                </div>
              </article>
            )
          })}
        </div>
      )}
      {onMore ? <Button className="mt-5" variant="outline" disabled={busy} onClick={onMore}>{locale === "ru" ? "Загрузить ещё" : "Load more"}</Button> : null}
    </section>
  )
}

const applicationStatuses = ["not_applied", "applied", "replied", "interview", "rejected", "hired"] as const
function statusLabel(status: typeof applicationStatuses[number], locale: Locale) {
  const labels = { not_applied: ["Not applied", "Не откликался"], applied: ["Applied", "Откликнулся"], replied: ["Replied", "Получен ответ"], interview: ["Interview", "Собеседование"], rejected: ["Rejected", "Отказ"], hired: ["Hired", "Принят"] }
  return labels[status][locale === "ru" ? 1 : 0]
}
