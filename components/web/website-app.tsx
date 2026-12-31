"use client"

import { analysisReadyProfileSchema } from "@/lib/analysis/schema"

import { BackendApiError } from "@/lib/backend/client"
import { LoadingState } from "./loading-state"

import { useCallback, useEffect, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import type { AnalysisFeedback, FreelancerProfile, Locale } from "@/lib/types"
import { resolveLocale } from "@/lib/i18n/locale"
import { getWebMessages } from "@/lib/i18n/web-messages"
import type { SkillSuggestionRequest } from "@/lib/skill-suggestions/schema"
import type { WebsiteApi } from "@/lib/web/api"
import { websiteApi } from "@/lib/web/api"
import { LocalAuthError } from "@/lib/web/repository"
import { createServerWebsite, type ServerWebsite } from "@/lib/web/server"
import { serverErrorMessage } from "@/lib/web/server-errors"
import { ServerAccountTools } from "./server-account"
import { DemoAnalysis } from "./demo-analysis"
import type { HistoryFilters, WebsiteRepository, WebsiteSnapshot } from "@/lib/web/types"
import type { VacancyDraft, WebHistoryEntry } from "@/lib/web/types"
import { createAnalysisRequest, createHistoryEntry } from "@/lib/web/history"
import { WebApiError } from "@/lib/web/api"
import { AppShell, type WebView } from "./app-shell"
import { AuthScreen } from "./auth-screen"
import { LanguageSwitch } from "./language-switch"
import { ProfileEditor } from "./profile-editor"
import { VacancyReview } from "./vacancy-review"
import { VacancySource } from "./vacancy-source"
import { AnalysisResult } from "./analysis-result"
import { HistoryView } from "./history-view"

import { createMetricsClient, deleteBrowserVisitor, sendBrowserMetrics } from "@/lib/metrics/client"
import { uuidSchema } from "@/lib/metrics/types"
import type { ClientContext, ClientEventName, ClientProperties } from "@/lib/metrics/types"

const noCampaignCodes: string[] = []
const emptyHistoryFilters: HistoryFilters = { applicationStatus: "", verdict: "" }
const emptySnapshot: WebsiteSnapshot = {
  user: null,
  profile: null,
  preferences: null,
  draft: null,
  history: [],
}

function initialLocale(): Locale {
  if (typeof window === "undefined") return "en"
  const stored = window.localStorage.getItem("fitcheck.locale")
  return stored === "ru" || stored === "en"
    ? stored
    : resolveLocale(window.navigator.language)
}

export function WebsiteApp({
  repository,
  api: suppliedApi,
  server: suppliedServer,
  metricsEnabled = false,
  knownCampaignCodes = noCampaignCodes,
}: {
  repository?: WebsiteRepository
  api?: WebsiteApi
  server?: ServerWebsite
  metricsEnabled?: boolean
  knownCampaignCodes?: string[]
}) {
  const metrics = useRef<ReturnType<typeof createMetricsClient> | null>(null)
  const observationGeneration = useRef(0)
  const navigationGeneration = useRef(0)
  // Async source callbacks retain the navigation version from their render.
  const [navigationVersion, setNavigationVersion] = useState(0)
  const viewedResults = useRef(new Set<string>())
  const campaignCodes = useRef(knownCampaignCodes)
  const observe = useCallback(<N extends ClientEventName,>(name: N, properties: ClientProperties[N], context?: ClientContext, generation = observationGeneration.current) => {
    if (generation !== observationGeneration.current) return
    try {
      if (context) metrics.current?.track(name, properties, context)
      else metrics.current?.track(name, properties)
    } catch { /* Telemetry cannot change product outcomes. */ }
  }, [])
  useEffect(() => {
    if (!metricsEnabled) return
    const client = createMetricsClient({ send: sendBrowserMetrics, deleteVisitor: deleteBrowserVisitor })
    metrics.current = client
    const generationRef = observationGeneration
    return () => {
      generationRef.current++
      if (metrics.current === client) metrics.current = null
      client.dispose()
    }
  }, [metricsEnabled])
  const [server] = useState(() => suppliedServer ?? (repository ? null : createServerWebsite()))
  useEffect(() => {
    if (!server) return
    const refreshIdentity = (event: StorageEvent) => {
      if (event.key !== "fitcheck.auth-change") return
      server.invalidateSession()
      window.location.reload()
    }
    window.addEventListener("storage", refreshIdentity)
    return () => window.removeEventListener("storage", refreshIdentity)
  }, [server])
  const api = suppliedApi ?? server?.api ?? websiteApi
  const [store] = useState<WebsiteRepository>(() => repository ?? server!.repository)
  const [locale, setLocale] = useState<Locale>("en")
  const [snapshot, setSnapshot] = useState<WebsiteSnapshot>(emptySnapshot)
  const [initialized, setInitialized] = useState(false)
  const [busy, setBusy] = useState(false)
  const [initialSessionUnavailable, setInitialSessionUnavailable] = useState(false)
  const [logoutPending, setLogoutPending] = useState(() => server?.logoutNeedsRetry?.() ?? false)
  const [authError, setAuthError] = useState<string | null>(null)
  const [view, setView] = useState<WebView>("analyze")
  const [analysisStep, setAnalysisStep] = useState<"source" | "review" | "analyzing" | "result">("source")
  const [draft, setDraft] = useState<VacancyDraft | null>(null)
  const [sourceVersion, setSourceVersion] = useState(0)
  const taskGeneration = useRef(0)
  const [activeEntry, setActiveEntry] = useState<WebHistoryEntry | null>(null)
  const [analysisError, setAnalysisError] = useState<string | null>(null)
  const [globalError, setGlobalError] = useState<string | null>(null)
  const [demo, setDemo] = useState(false)
  const [guestEnabled, setGuestEnabled] = useState(false)
  const [historyFilters, setHistoryFilters] = useState<HistoryFilters>(emptyHistoryFilters)
  const historyFiltersRef = useRef(emptyHistoryFilters)
  const [historyBusy, setHistoryBusy] = useState(false)
  const historyRequest = useRef(0)
  const historyRevision = useRef(0)
  const historyPending = useRef(false)
  const deferredHistoryRefresh = useRef<number | null>(null)
  const copy = getWebMessages(locale)

  useEffect(() => {
    if (!server) return
    const hidePrivateData = () => {
      observationGeneration.current++
      taskGeneration.current++
      historyRequest.current++
      historyPending.current = false
      setHistoryBusy(false)
      setHistoryFilters(emptyHistoryFilters)
      historyFiltersRef.current = emptyHistoryFilters
      viewedResults.current.clear()
      setSnapshot(emptySnapshot)
      setDraft(null)
      setActiveEntry(null)
      setAnalysisStep("source")
      setView("analyze")
      setDemo(false)
    }
    window.addEventListener("fitcheck:session-ended", hidePrivateData)
    return () => window.removeEventListener("fitcheck:session-ended", hidePrivateData)
  }, [server])

  function commitHistoryFilters(filters: HistoryFilters) {
    historyFiltersRef.current = filters
    setHistoryFilters(filters)
  }

  useEffect(() => {
    let active = true
    const configRequest = server?.authConfig().catch(() => undefined)
    void configRequest?.then(config => {
      if (active) setGuestEnabled(config?.guestEnabled ?? false)
    })
    Promise.all([store.loadSnapshot(), configRequest])
      .then(([loaded, config]) => {
        if (!active) return
        setSnapshot(loaded)
        setDraft(loaded.draft)
        const loadedLocale = loaded.preferences?.locale ?? initialLocale()
        setLocale(loadedLocale)
        const rawCampaign = new URLSearchParams(window.location.search).get("utm_campaign")
        const campaign = rawCampaign === null ? "direct" : campaignCodes.current.includes(rawCampaign) && /^[a-z][a-z0-9_]{0,79}$/.test(rawCampaign) ? rawCampaign : "other"
        const offersDemo = config?.guestEnabled ?? false
        observe("page_viewed", { locale: loadedLocale, campaign, ...(server && !loaded.user && !server.logoutNeedsRetry?.() ? {
          entryVariant: offersDemo ? "guest_first" : "login_first",
        } : {}) })
        if (!loaded.profile) setView("profile")
      })
      .catch(error => {
        if (!active) return
        setInitialSessionUnavailable(server?.hasOutageLogoutTarget?.() ?? false)
        setGlobalError(serverErrorMessage(error, initialLocale()))
      })
      .finally(() => active && setInitialized(true))
    return () => {
      active = false
    }
  }, [store, server, observe])

  useEffect(() => {
    document.documentElement.lang = locale
  }, [locale])

  async function refresh(afterAnalysis = false) {
    const generation = observationGeneration.current
    const sequence = historyRequest.current
    const revision = historyRevision.current
    const pending = historyPending.current
    const loaded = await store.loadSnapshot(historyFiltersRef.current)
    if (afterAnalysis && generation !== observationGeneration.current) return
    if (snapshot.user && loaded.user?.id !== snapshot.user.id) {
      observationGeneration.current++
      resumed.current = false
      setActiveEntry(null); setAnalysisStep("source"); setView(loaded.profile ? "analyze" : "profile")
      commitHistoryFilters(emptyHistoryFilters)
      historyRequest.current++; historyPending.current = false; setHistoryBusy(false)
      if (server && loaded.user?.emailVerified) Object.assign(loaded, await server.loadHistory())
    }
    // A locale/profile refresh must not replace a newer history page or status update.
    const canReplaceHistory = () => !pending && sequence === historyRequest.current && revision === historyRevision.current
    setSnapshot(current => canReplaceHistory() || current.user?.id !== loaded.user?.id
      ? loaded : { ...loaded, history: current.history, historyCursor: current.historyCursor, suitableCount: current.suitableCount, currentVerdictThreshold: current.currentVerdictThreshold, historyUnavailable: current.historyUnavailable,
          preferences: loaded.preferences && current.preferences ? { ...loaded.preferences, verdictThreshold: current.preferences.verdictThreshold } : loaded.preferences })
    setDraft(loaded.draft)
    if (loaded.preferences) setLocale(loaded.preferences.locale)
    if (afterAnalysis && loaded.user?.emailVerified && !canReplaceHistory()) {
      await refreshPublishedHistory(generation)
    }
  }

  async function refreshPublishedHistory(generation: number): Promise<void> {
    if (!server || generation !== observationGeneration.current) return
    if (historyPending.current) {
      deferredHistoryRefresh.current = generation
      return
    }
    const filters = historyFiltersRef.current
    await updateHistory(() => server.loadHistory(null, filters), filters)
  }

  async function updateHistory(load: () => Promise<Pick<WebsiteSnapshot, "history" | "historyCursor" | "suitableCount" | "currentVerdictThreshold" | "historyUnavailable">>, filters: HistoryFilters, append = false) {
    const sequence = ++historyRequest.current
    const generation = observationGeneration.current
    historyPending.current = true
    setHistoryBusy(true)
    try {
      let page
      try {
        page = await load()
      } catch (error) {
        if (!append || !server || !(error instanceof BackendApiError) || error.status !== 400 || error.code !== "invalid_request") throw error
        if (sequence !== historyRequest.current || generation !== observationGeneration.current) return
        // A cursor issued before a threshold change is scoped to the old selection.
        page = await server.loadHistory(null, filters)
        append = false
      }
      if (sequence !== historyRequest.current || generation !== observationGeneration.current) return
      historyRevision.current++
      commitHistoryFilters(filters)
      setSnapshot(current => ({ ...current, ...page, history: append && current.currentVerdictThreshold === page.currentVerdictThreshold
        ? [...current.history, ...page.history] : page.history }))
    } catch (error) {
      if (sequence === historyRequest.current && generation === observationGeneration.current) throw error
    } finally {
      if (sequence === historyRequest.current) {
        historyPending.current = false
        setHistoryBusy(false)
        const deferred = deferredHistoryRefresh.current
        deferredHistoryRefresh.current = null
        // A completed analysis may have been published after this page was read.
        if (deferred === generation && generation === observationGeneration.current) {
          void refreshPublishedHistory(generation).catch(error => {
            if (generation === observationGeneration.current) setGlobalError(serverErrorMessage(error, locale))
          })
        }
      }
    }
  }

  const resumed = useRef(false)
  useEffect(() => {
    if (!server || !snapshot.user?.emailVerified || resumed.current || !server.hasPendingAnalysis()) return
    resumed.current = true
    let active = true
    const task = taskGeneration.current
    setAnalysisStep("analyzing")
    void server.resumeAnalysis().then(result => {
      if (!active || !result || task !== taskGeneration.current) return
      setActiveEntry(result.entry); setAnalysisStep("result"); setView("analyze")
      void refresh(true).catch(error => setGlobalError(serverErrorMessage(error, locale)))
    }).catch(error => { if (active && task === taskGeneration.current) { setGlobalError(serverErrorMessage(error, locale)); setAnalysisStep("source") } })
    return () => { active = false }
  }, [server, snapshot.user?.id, snapshot.user?.emailVerified]) // eslint-disable-line react-hooks/exhaustive-deps

  async function guarded(action: () => Promise<void>) {
    setGlobalError(null)
    try { await action() } catch (error) { setGlobalError(serverErrorMessage(error, locale)) }
  }

  async function signOut() {
    setLogoutPending(true)
    setBusy(true)
    const logout = store.signOut()
    observationGeneration.current++
    taskGeneration.current++
    historyRequest.current++; historyPending.current = false; setHistoryBusy(false); commitHistoryFilters(emptyHistoryFilters)
    resumed.current = false
    setSnapshot(emptySnapshot); setDraft(null); setActiveEntry(null); setAnalysisStep("source"); setView("analyze")
    setDemo(false)
    try {
      await logout
      setLogoutPending(false)
      setInitialSessionUnavailable(false)
    } finally { setBusy(false) }
  }

  async function createAccount(input: {
    name: string
    email: string
    password: string
  }) {
    const generation = observationGeneration.current
    setBusy(true)
    setAuthError(null)
    try {
      const user = await store.createUser(input)
      if (!server) observe("local_registration_completed", { locale }, undefined, generation)
      if (!server) await store.saveLocale(user.id, locale)
      await refresh()
      setView("profile")
    } catch (error) {
      setAuthError(authErrorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  async function signIn(input: { email: string; password: string }) {
    const generation = observationGeneration.current
    setBusy(true)
    setAuthError(null)
    try {
      await store.authenticate(input.email, input.password)
      if (!server) observe("local_login_completed", { locale }, undefined, generation)
      await refresh()
    } catch (error) {
      setAuthError(authErrorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  function authErrorMessage(error: unknown) {
    if (server) return serverErrorMessage(error, locale)
    if (!(error instanceof LocalAuthError)) return copy.authError
    return {
      duplicate_email: copy.duplicateEmail,
      unknown_email: copy.unknownEmail,
      incorrect_password: copy.incorrectPassword,
    }[error.code]
  }

  async function changeLocale(nextLocale: Locale) {
    setLocale(nextLocale)
    window.localStorage.setItem("fitcheck.locale", nextLocale)
    if (snapshot.user && (!server || snapshot.user.emailVerified)) {
      await store.saveLocale(snapshot.user.id, nextLocale)
      await refresh()
    }
  }

  async function saveProfile(profile: FreelancerProfile) {
    if (!snapshot.user) return
    const generation = observationGeneration.current
    await store.saveProfile(snapshot.user.id, profile)
    observe("profile_saved", { locale }, undefined, generation)
    await refresh()
    setView("analyze")
  }

  async function reviewDraft(nextDraft: VacancyDraft) {
    if (!snapshot.user || sourceVersion !== taskGeneration.current
      || navigationVersion !== navigationGeneration.current) return
    setGlobalError(null)
    await store.saveDraft(snapshot.user.id, nextDraft)
    if (sourceVersion !== taskGeneration.current
      || navigationVersion !== navigationGeneration.current) return
    setDraft(nextDraft)
    setAnalysisStep("review")
  }

  async function backToSource(nextDraft: VacancyDraft) {
    if (!snapshot.user) return
    await store.saveDraft(snapshot.user.id, nextDraft)
    setDraft(nextDraft)
    setAnalysisStep("source")
  }

  async function startAnalysis(nextDraft: VacancyDraft) {
    if (!snapshot.user || !snapshot.profile) return
    const generation = observationGeneration.current
    const task = taskGeneration.current
    await store.saveDraft(snapshot.user.id, nextDraft)
    if (generation !== observationGeneration.current || task !== taskGeneration.current) return
    setDraft(nextDraft)
    if (!analysisReadyProfileSchema.safeParse(snapshot.profile).success) {
      setView("profile")
      return
    }
    observe("analysis_requested", { flow: "account", locale, inputMode: nextDraft.sourceMode })
    setAnalysisStep("analyzing")
    setAnalysisError(null)
    try {
      const request = createAnalysisRequest({ profile: snapshot.profile, draft: nextDraft, locale, history: snapshot.history })
      const result = api.analyzeVacancyWithContext
        ? await api.analyzeVacancyWithContext(request)
        : { analysis: await api.analyzeVacancy(request) }
      if (generation !== observationGeneration.current) return
      const entry = ("entry" in result ? result.entry : undefined) ?? createHistoryEntry({ userId: snapshot.user.id, profile: snapshot.profile, job: request.job, analysis: result.analysis, providerOperationId: result.operationId })
      await store.addHistory(entry)
      if (generation !== observationGeneration.current) return
      if (!server) setSnapshot((current) => ({ ...current, history: [entry, ...current.history].slice(0, 50) }))
      if (task !== taskGeneration.current) {
        if (server) await guarded(() => refresh(true))
        return
      }
      setActiveEntry(entry)
      setAnalysisStep("result")
      if (server) await guarded(() => refresh(true))
    } catch (error) {
      if (generation !== observationGeneration.current || task !== taskGeneration.current) return
      setAnalysisError(analysisErrorMessage(error))
      setAnalysisStep("review")
    }
  }

  function navigate(nextView: WebView) {
    setNavigationVersion(++navigationGeneration.current)
    if (nextView === "analyze") {
      void guarded(analyzeAnother)
      return
    }
    if (nextView === "history" && view !== "history") observe("history_viewed", {})
    setView(nextView)
    if (analysisStep === "analyzing") setAnalysisStep("source")
  }

  function analysisErrorMessage(error: unknown) {
    if (server) return serverErrorMessage(error, locale)
    if (!(error instanceof WebApiError)) return copy.analysisFailed
    switch (error.code) {
      case "server_not_configured": return copy.serverNotConfigured
      case "analysis_rate_limit": return copy.analysisRateLimit
      case "analysis_timeout": return copy.analysisTimeout
      case "analysis_invalid_output": return copy.analysisInvalidOutput
      case "analysis_upstream": return copy.analysisUpstream
      case "origin_not_allowed": return copy.originNotAllowed
      case "network_error": return copy.networkError
      case "invalid_response": return copy.invalidResponse
      default: return copy.analysisFailed
    }
  }

  function skillSuggestionErrorMessage(error: unknown) {
    if (server) return serverErrorMessage(error, locale)
    if (!(error instanceof WebApiError)) return copy.skillSuggestionsFailed
    switch (error.code) {
      case "suggestions_rate_limit": return copy.suggestionsRateLimit
      case "suggestions_timeout": return copy.suggestionsTimeout
      case "suggestions_invalid_output": return copy.suggestionsInvalidOutput
      case "suggestions_upstream": return copy.suggestionsUpstream
      case "server_not_configured": return copy.suggestionsServerNotConfigured
      case "network_error": return copy.suggestionsNetworkError
      case "invalid_response": return copy.suggestionsInvalidResponse
      default: return copy.skillSuggestionsFailed
    }
  }

  async function suggestProfileSkills(input: SkillSuggestionRequest) {
    observe("skills_requested", { locale })
    try {
      return await api.suggestSkills(input)
    } catch (error) {
      throw new Error(skillSuggestionErrorMessage(error))
    }
  }

  async function saveFeedback(feedback: Omit<AnalysisFeedback, "createdAt">) {
    if (!snapshot.user || !activeEntry) return
    const generation = observationGeneration.current
    const saved = { ...feedback, createdAt: new Date().toISOString() }
    await store.saveFeedback(snapshot.user.id, activeEntry.id, saved)
    observe("feedback_saved", { resultId: resultId(activeEntry), predictedScore: activeEntry.analysis.score, correctedScore: feedback.correctedScore }, resultContext(activeEntry), generation)
    const update = (entry: WebHistoryEntry) => entry.id === activeEntry.id ? { ...entry, feedback: saved } : entry
    setSnapshot((current) => ({ ...current, history: current.history.map(update) }))
    setActiveEntry((current) => current ? update(current) : current)
  }

  async function reanalyze(entry: WebHistoryEntry) {
    if (!analysisReadyProfileSchema.safeParse(snapshot.profile).success) {
      setView("profile")
      return
    }
    if (!server) return
    const generation = observationGeneration.current
    const navigation = navigationGeneration.current
    const previousView = view
    const previousStep = analysisStep
    let completed = false
    setView("analyze")
    setAnalysisStep("analyzing")
    try {
      const result = await server.reanalyze(entry.id)
      if (generation !== observationGeneration.current) return
      if (navigation === navigationGeneration.current) setActiveEntry(result.entry)
      completed = true
      await refresh(true)
    } finally {
      if (generation === observationGeneration.current && navigation === navigationGeneration.current) {
        setAnalysisStep(completed ? "result" : previousStep)
        if (!completed) setView(previousView)
      }
    }
  }

  function resultId(entry: WebHistoryEntry) {
    return uuidSchema.safeParse(entry.providerOperationId).success ? entry.providerOperationId! : entry.id
  }
  function resultContext(entry: WebHistoryEntry): ClientContext {
    return uuidSchema.safeParse(entry.providerOperationId).success ? { operationId: entry.providerOperationId } : {}
  }
  useEffect(() => {
    if (!snapshot.user || (server && !snapshot.user.emailVerified) || view !== "analyze" || analysisStep !== "result" || !activeEntry) return
    const entry = activeEntry
    const id = resultId(entry)
    const generation = observationGeneration.current
    function observeVisibleResult() {
      if (document.visibilityState !== "visible" || generation !== observationGeneration.current || viewedResults.current.has(id)) return
      viewedResults.current.add(id)
      observe("analysis_result_viewed", { flow: "account", resultId: id, predictedScore: entry.analysis.score }, resultContext(entry), generation)
    }
    observeVisibleResult()
    document.addEventListener("visibilitychange", observeVisibleResult)
    return () => document.removeEventListener("visibilitychange", observeVisibleResult)
  }, [view, analysisStep, activeEntry, observe, snapshot.user, server])

  function openHistory(entry: WebHistoryEntry) {
    const restoredDraft: VacancyDraft = {
      ...entry.job,
      id: entry.job.id,
      sourceMode: entry.job.url ? "url" : "text",
      ...(entry.job.url ? { sourceUrl: entry.job.url } : {}),
      title: entry.job.title,
      description: entry.job.description,
      skills: entry.job.skills,
      ...(entry.job.budgetCurrency ? { budgetCurrency: entry.job.budgetCurrency } : {}),
      ...(entry.job.hourlyRateMin === undefined ? {} : { hourlyRateMin: entry.job.hourlyRateMin }),
      ...(entry.job.hourlyRateMax === undefined ? {} : { hourlyRateMax: entry.job.hourlyRateMax }),
      ...(entry.job.fixedBudget === undefined ? {} : { fixedBudget: entry.job.fixedBudget }),
      ...(entry.job.fixedBudgetMax === undefined ? {} : { fixedBudgetMax: entry.job.fixedBudgetMax }),
      updatedAt: entry.createdAt,
    }
    setDraft(restoredDraft)
    setActiveEntry(entry)
    setAnalysisStep("result")
    setView("analyze")
  }

  async function analyzeAnother() {
    if (!snapshot.user) return
    const previousGeneration = taskGeneration.current
    const generation = ++taskGeneration.current
    const navigation = navigationGeneration.current
    try {
      await store.saveDraft(snapshot.user.id, null)
    } catch (error) {
      if (generation === taskGeneration.current) taskGeneration.current = previousGeneration
      throw error
    }
    if (generation !== taskGeneration.current) return
    server?.forgetPendingAnalysis()
    setDraft(null)
    setSourceVersion(generation)
    setSnapshot(current => ({ ...current, draft: null }))
    setAnalysisError(null)
    if (navigation === navigationGeneration.current) {
      setActiveEntry(null)
      setAnalysisStep("source")
      setView(snapshot.profile ? "analyze" : "profile")
    }
  }

  async function clearHistory() {
    if (!snapshot.user || !window.confirm(copy.clearHistoryConfirmation)) return
    const generation = observationGeneration.current
    await store.clearHistory(snapshot.user.id)
    observe("history_cleared", {}, undefined, generation)
    if (generation !== observationGeneration.current) return
    setSnapshot((current) => ({ ...current, history: [], historyCursor: null, suitableCount: 0 }))
  }

  async function deleteAccount() {
    if (!snapshot.user || !window.confirm(copy.deleteAccountConfirmation)) return
    await store.deleteUser(snapshot.user.id)
    historyRequest.current++; historyPending.current = false; setHistoryBusy(false); commitHistoryFilters(emptyHistoryFilters)
    if (!server) observe("local_account_deleted", {})
    observationGeneration.current++
    viewedResults.current.clear()
    // The bridge rotates the cookie even when journal deletion delivery fails.
    // Keep the owned client: deleteVisitor clears its old queue/session itself.
    const client = metrics.current
    void (async () => {
      try {
        const delivered = client ? await client.deleteVisitor() : await deleteBrowserVisitor()
        if (!delivered) console.info("FitCheck metrics: visitor deletion observation was not delivered")
      } catch { console.info("FitCheck metrics: visitor deletion observation was not delivered") }
    })()
    setSnapshot(emptySnapshot)
    setDraft(null)
    setActiveEntry(null)
    setView("analyze")
    setAnalysisStep("source")
  }

  function content() {
    if (view === "profile") {
      return <div className="space-y-6"><ProfileEditor key={JSON.stringify(snapshot.profile)} profile={snapshot.profile} locale={locale} copy={copy} onSave={value => guarded(() => saveProfile(value))} onSuggestSkills={suggestProfileSkills} onSkillsAccepted={(count) => observe("skills_accepted", { locale, count })} />{server ? <section className="mx-auto max-w-3xl glass-panel rounded-3xl p-5 sm:p-8">
        <label htmlFor="verdict-threshold" className="block text-lg font-semibold">{locale === "ru" ? "Личный порог «Подходит»" : "Personal suitability threshold"}</label>
        <p className="mt-2 text-sm text-muted-foreground">{locale === "ru" ? "Задача подходит, если балл равен порогу или выше. История отбирается по текущему порогу; исходные результаты сохраняются." : "A task is suitable when its score meets or exceeds this threshold. History uses your current threshold; original results are preserved."}</p>
        <select id="verdict-threshold" className="field-surface mt-4 p-2" disabled={historyBusy} value={snapshot.currentVerdictThreshold ?? snapshot.preferences?.verdictThreshold ?? 70} onChange={event => {
          const threshold = Number(event.target.value)
          const generation = observationGeneration.current
          void guarded(() => updateHistory(async () => {
            await server.saveVerdictThreshold(threshold)
            if (generation !== observationGeneration.current) return { history: [] }
            setSnapshot(current => ({
              ...current,
              preferences: current.preferences ? { ...current.preferences, verdictThreshold: threshold } : null,
              history: [],
              historyCursor: null,
              suitableCount: undefined,
              currentVerdictThreshold: undefined,
              historyUnavailable: true,
            }))
            return server.loadHistory(null, historyFiltersRef.current)
          }, historyFiltersRef.current))
        }}>{[50, 55, 60, 65, 70, 75, 80, 85, 90].map(value => <option key={value} value={value}>{value}</option>)}</select>
      </section> : null}{server ? <ServerAccountTools server={server} locale={locale} refresh={refresh} /> : null}<section className="mx-auto max-w-3xl glass-panel rounded-3xl border-danger/20 p-5 sm:p-8"><h2 className="text-lg font-semibold">{copy.localDataTitle}</h2><p className="mt-2 text-sm text-muted-foreground">{copy.localDataDescription}</p><p className="mt-3 text-sm font-medium">{snapshot.user?.email}</p><Button type="button" variant="destructive" className="mt-5" onClick={() => guarded(deleteAccount)}>{copy.deleteAccount}</Button></section></div>
    }
    if (view === "history") {
      return <HistoryView threshold={snapshot.currentVerdictThreshold} suitableCount={snapshot.suitableCount} unavailable={snapshot.historyUnavailable} entries={snapshot.history} locale={locale} copy={copy} filters={historyFilters} busy={historyBusy} onOpen={openHistory} onClear={() => guarded(clearHistory)}
        onReanalyze={server ? entry => guarded(() => reanalyze(entry)) : undefined}
        onFilter={server ? filters => guarded(() => updateHistory(() => server.loadHistory(null, filters), filters)) : undefined}
        onMore={server && snapshot.historyCursor ? () => guarded(() => updateHistory(() => server.loadHistory(snapshot.historyCursor, historyFilters), historyFilters, true)) : undefined}
        onStatus={server ? (entry, status) => guarded(() => updateHistory(async () => { await server.setApplicationStatus(entry.id, status); return server.loadHistory(null, historyFilters) }, historyFilters)) : undefined} />
    }
    if (analysisStep === "review" && draft) {
      return <div className="space-y-4">{analysisError ? <div role="alert" className="error-notice mx-auto max-w-4xl text-sm">{analysisError}</div> : null}<VacancyReview draft={draft} copy={copy} onBack={value => guarded(() => backToSource(value))} onAnalyze={value => guarded(() => startAnalysis(value))} /></div>
    }
    if (analysisStep === "analyzing") {
      return <LoadingState label={copy.analyzingVacancy} />
    }
    if (analysisStep === "result" && activeEntry) {
      return <div className="space-y-4">{server ? <Button onClick={() => guarded(() => reanalyze(activeEntry))}>{copy.reanalyzeCurrentProfile}</Button> : null}<AnalysisResult key={activeEntry.id} entry={activeEntry} copy={copy} onBack={() => setAnalysisStep("source")} onAnalyzeAnother={() => guarded(analyzeAnother)} onSaveFeedback={value => guarded(() => saveFeedback(value))} /></div>
    }
    return <VacancySource key={`${snapshot.user?.id}:${sourceVersion}`} copy={copy} initialDraft={draft} onInputStarted={(inputMode) => observe("vacancy_input_started", { flow: "account", locale, inputMode })} onLoadUrl={(url) => { observe("extraction_requested", { flow: "account", locale, inputMode: "url" }); return api.extractVacancy(url) }} onLoadText={text => { observe("extraction_requested", { flow: "account", locale, inputMode: "text" }); return api.extractVacancyText(text) }} onReview={reviewDraft} />
  }

  if (!initialized) {
    return <main className="grid min-h-svh place-items-center p-4"><LoadingState label={copy.loading} /></main>
  }

  if (logoutPending) {
    return <main className="grid min-h-svh place-items-center p-4">
      <section className="glass-panel grid w-full max-w-md gap-4 rounded-3xl p-6">
        {globalError ? <p role="alert">{globalError}</p> : null}
        <Button disabled={busy} onClick={() => void guarded(signOut)}>{busy ? copy.loading : copy.signOut}</Button>
      </section>
    </main>
  }

  if (!snapshot.user) {
    if (server && guestEnabled && demo) return <DemoAnalysis server={server} locale={locale} observe={observe} onAccount={() => { setDemo(false) }} />
    if (server) return (
      <main className="grid min-h-svh place-items-center p-4">
        <section className="glass-panel grid w-full max-w-md gap-4 rounded-3xl p-6">
          <h1 className="text-2xl font-semibold">FitCheck</h1>
          {globalError ? <p role="alert">{globalError}</p> : null}
          <Button variant={guestEnabled ? "outline" : "default"} disabled={busy} onClick={() => {
            setBusy(true)
            void guarded(async () => {
              const target = await server.startPortalSignIn(locale)
              const delivery = metrics.current?.flush()
              if (delivery) await Promise.race([delivery, new Promise(resolve => setTimeout(resolve, 750))])
              window.location.assign(target)
            }).finally(() => setBusy(false))
          }}>{locale === "ru" ? "Войти через Payment Portal" : "Continue with Payment Portal"}</Button>
          {initialSessionUnavailable ? <Button variant="outline" disabled={busy} onClick={() => void guarded(signOut)}>{copy.signOut}</Button> : null}
          {guestEnabled && !globalError ? <Button onClick={() => {
            setDemo(true)
          }}>{copy.tryDemo}</Button> : null}
          <LanguageSwitch locale={locale} label={copy.language} onChange={changeLocale} />
        </section>
      </main>
    )
    return (
      <div className="relative">
        <div className="absolute right-4 top-4 z-10"><LanguageSwitch locale={locale} label={copy.language} onChange={changeLocale} /></div>
        <AuthScreen copy={copy} error={authError ?? globalError} busy={busy} onCreate={createAccount} onSignIn={signIn} serverAccount={Boolean(server)} onDemo={server ? () => setDemo(true) : undefined} onRetry={globalError ? () => guarded(refresh) : undefined} />
      </div>
    )
  }


  return (
    <AppShell user={snapshot.user} locale={locale} copy={copy} activeView={view} onNavigate={navigate} onLocaleChange={value => guarded(() => changeLocale(value))} onSignOut={() => guarded(signOut)}>
      {globalError ? <div role="alert" className="error-notice mb-4 space-y-3 text-sm">{globalError}<Button variant="outline" onClick={() => guarded(async () => { await refresh(); if (server?.hasPendingAnalysis()) { const result = await server.resumeAnalysis(); if (result) { setActiveEntry(result.entry); setAnalysisStep("result"); setView("analyze") } } })}>{copy.retry}</Button>{server?.hasPendingAnalysis() ? <Button variant="outline" onClick={() => { server.forgetPendingAnalysis(); setGlobalError(null) }}>{locale === "ru" ? "Начать новый анализ" : "Start a new analysis"}</Button> : null}</div> : null}
      {content()}
    </AppShell>
  )
}
