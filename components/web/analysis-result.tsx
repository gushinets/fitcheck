"use client"

import { useState } from "react"
import { ScoreGauge } from "./score-gauge"
import { ArrowLeft, CheckCircle2, RotateCcw, TriangleAlert } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import type { WebMessages } from "@/lib/i18n/web-messages"
import type { WebHistoryEntry } from "@/lib/web/types"
import { formatMoney, formatRateRange } from "@/lib/currency"
import { compareHourlyRate } from "@/lib/analysis/currency"

export function AnalysisResult({
  entry,
  copy,
  onBack,
  onAnalyzeAnother,
  onSaveFeedback,
}: {
  entry: WebHistoryEntry
  copy: WebMessages
  onBack: () => void
  onAnalyzeAnother: () => void
  onSaveFeedback: (feedback: { correctedScore: number; note?: string }) => void
}) {
  const [correcting, setCorrecting] = useState(false)
  const [score, setScore] = useState(String(entry.feedback?.correctedScore ?? entry.analysis.score))
  const [note, setNote] = useState(entry.feedback?.note ?? "")
  const analysis = entry.analysis
  const threshold = analysis.verdictThreshold
  const isGo = analysis.status === "GO"
  const fitCondition = isGo && analysis.risks.length ? analysis.fitCondition?.trim() : undefined
  const rateComparison = entry.profile ? compareHourlyRate(entry.profile, entry.job) : null
  const currencyNotice = rateComparison === "conversion_required" ? copy.rateConversionRequired
    : rateComparison === "unknown_currency" ? copy.rateCurrencyUnknown
      : (entry.job.fixedBudget !== undefined || entry.job.fixedBudgetMax !== undefined) && rateComparison === "no_hourly_budget" ? copy.noHourlyBudget : null
  const unverified = analysis.unverifiedRequirements ?? []
  const breakdown = [
    [copy.skills, analysis.breakdown.skills],
    [copy.experience, entry.profile && entry.profile.experienceYears == null ? null : analysis.breakdown.experience],
    [copy.rate, analysis.breakdown.rate],
    [copy.english, entry.profile && entry.profile.englishLevel == null ? null : analysis.breakdown.english],
    [copy.requirements, analysis.breakdown.requirements],
  ] as const

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button type="button" onClick={onBack} className="inline-flex items-center gap-2 text-sm font-medium text-primary hover:underline">
          <ArrowLeft className="size-4" aria-hidden="true" />{copy.backToSelection}
        </button>
        <Button variant="outline" onClick={onAnalyzeAnother}><RotateCcw className="size-4" aria-hidden="true" />{copy.analyzeAnother}</Button>
      </div>
      <div className="glass-panel grid items-center gap-6 rounded-3xl p-4 sm:grid-cols-[minmax(0,200px)_minmax(0,1fr)] sm:p-8">
        <div role="group" aria-label={copy.fitScore} className="flex shrink-0 flex-col items-center gap-3 w-full">
          <ScoreGauge score={analysis.score} threshold={threshold} low={!isGo} label={`${copy.fitScore} ${analysis.score} ${copy.outOf100}`} />
          <p className="text-center text-sm text-muted-foreground">
            {threshold === undefined ? copy.verdictThresholdUnknown : <>
              <span className="block font-medium text-foreground">{copy.verdictThreshold.replace("{threshold}", String(threshold))}</span>
              <span className="mt-1 block">{analysis.score >= threshold ? copy.verdictThresholdReached : copy.verdictThresholdBelow}</span>
            </>}
          </p>
        </div>
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">{entry.job.title}</h1>
          <dl className="mt-3 space-y-1 text-sm text-muted-foreground">
            {entry.profile ? <div className="flex flex-wrap gap-x-2"><dt>{copy.preferredRate}:</dt><dd>{formatMoney(entry.profile.preferredRate, entry.profile.rateCurrency, copy.currencyUnspecified)}{copy.perHour}</dd></div> : null}
            {entry.job.hourlyRateMin !== undefined || entry.job.hourlyRateMax !== undefined ? <div className="flex flex-wrap gap-x-2"><dt>{copy.rate}:</dt><dd>{formatMoney(formatRateRange(entry.job.hourlyRateMin, entry.job.hourlyRateMax), entry.job.budgetCurrency, copy.currencyUnspecified)}{copy.perHour}</dd></div> : null}
            {entry.job.fixedBudget !== undefined || entry.job.fixedBudgetMax !== undefined ? <div className="flex flex-wrap gap-x-2"><dt>{copy.fixedBudget}:</dt><dd>{formatMoney(entry.job.fixedBudgetMax === undefined ? entry.job.fixedBudget! : formatRateRange(entry.job.fixedBudget, entry.job.fixedBudgetMax), entry.job.budgetCurrency, copy.currencyUnspecified)}</dd></div> : null}
          </dl>
          {currencyNotice ? <p className="mt-3 text-sm text-muted-foreground">{currencyNotice}</p> : null}
          <div className="mt-4">
            <span className={`inline-flex rounded-full px-3 py-1 text-xs font-bold ${isGo ? "bg-success-muted text-success" : "bg-danger-muted text-danger"}`}>{isGo ? copy.go : copy.noGo}</span>
            {fitCondition ? <p role="note" aria-label={copy.fitCondition} className="mt-3 rounded-xl bg-warning-muted p-3 text-sm leading-6 text-warning-foreground">{fitCondition}</p> : null}
            <h2 className="mt-3 text-xl font-semibold tracking-tight">{analysis.label}</h2>
            <p className="mt-3 leading-7 text-muted-foreground">{analysis.summary}</p>
          </div>
          <div className="mt-5 border-t border-border pt-5">
            {!correcting ? (
              <Button variant="outline" className="w-full sm:w-auto" onClick={() => setCorrecting(true)}>{copy.correctScore}</Button>
            ) : (
              <form onSubmit={(event) => { event.preventDefault(); const correctedScore = Number(score); if (correctedScore >= 0 && correctedScore <= 100) { onSaveFeedback({ correctedScore, ...(note.trim() ? { note: note.trim() } : {}) }); setCorrecting(false) } }} className="space-y-4">
                <div className="space-y-1.5"><Label htmlFor="corrected-score">{copy.correctedScore}</Label><Input id="corrected-score" type="number" min={0} max={100} value={score} onChange={(event) => setScore(event.target.value)} /></div>
                <div className="space-y-1.5"><Label htmlFor="feedback-note">{copy.feedbackNote}</Label><textarea id="feedback-note" value={note} onChange={(event) => setNote(event.target.value)} className="min-h-24 w-full field-surface rounded-xl px-3 py-2 text-sm" /></div>
                <div className="flex flex-wrap gap-2"><Button type="submit">{copy.saveFeedback}</Button><Button type="button" variant="ghost" onClick={() => setCorrecting(false)}>{copy.cancel}</Button></div>
              </form>
            )}
          </div>
        </div>
      </div>
      <div className="grid gap-6 md:grid-cols-2">
        <ListCard title={copy.strengths} items={analysis.strengths} tone="success" emptyMessage={copy.noConfirmedStrengths} />
        <ListCard title={copy.risks} items={analysis.risks} tone="warning" emptyMessage={copy.noIdentifiedRisks} />
      </div>
      {unverified.length ? <ListCard title={copy.unverifiedRequirements} items={unverified.map(item => item.requirement)} tone="warning" /> : null}
      <div className="glass-panel rounded-3xl p-4 sm:p-8">
        <h2 className="text-xl font-semibold">{copy.fitBreakdown}</h2>
        <div className="mt-6 space-y-4">
          {breakdown.map(([label, value]) => (
            <div key={label}>
              <div className="mb-2 flex justify-between text-sm"><span>{label}</span><strong>{value ?? copy.notEvaluated}</strong></div>
              {value !== null ? <div className="progress-track h-2 overflow-hidden rounded-full"><div className="progress-value h-full rounded-full" style={{ width: `${value}%` }} /></div> : null}
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}

function ListCard({ title, items, tone, emptyMessage }: { title: string; items: string[]; tone: "success" | "warning"; emptyMessage?: string }) {
  const Icon = tone === "success" ? CheckCircle2 : TriangleAlert
  return <div className="glass-panel rounded-3xl p-4 sm:p-6"><h2 className="text-xl font-semibold">{title}</h2>{!items.length && emptyMessage ? <p className="mt-5 text-sm text-muted-foreground">{emptyMessage}</p> : <ul className="mt-5 space-y-4">{items.map((item) => <li key={item} className="flex gap-3 text-sm leading-6"><Icon className={`mt-1 size-4 shrink-0 ${tone === "success" ? "text-success" : "text-warning"}`} aria-hidden="true" /><span>{item}</span></li>)}</ul>}</div>
}
