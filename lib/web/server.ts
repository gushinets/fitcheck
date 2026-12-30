import { z } from "zod"
import { BackendApiError, createBackendClient } from "@/lib/backend/client"
import type { AnalysisRequest, Locale } from "@/lib/types"
import type { WebsiteApi } from "./api"
import type { HistoryFilters, LocalUser, VacancyDraft, WebHistoryEntry, WebsiteRepository, WebsiteSnapshot } from "./types"
import { draftToJob } from "./history"
import { createWebsiteRepository } from "./repository"
import { batchLocalExport } from "./local-export"
import * as s from "./server-contracts"

const empty = (): WebsiteSnapshot => ({ user: null, profile: null, preferences: null, draft: null, history: [] })
const voidSchema = z.undefined()
export class WebsiteServerError extends Error {
  constructor(public readonly code: string) { super(code) }
}
const storage = () => typeof window === "undefined" ? undefined : window.localStorage
const guestStorage = () => typeof window === "undefined" ? undefined : window.sessionStorage
const PENDING_ANALYSIS = "fitcheck.pending-analysis."
const LOGOUT_PENDING = "fitcheck.logout-pending"
const DEMO_RESULT = "fitcheck.demo-result"
function demoReceipt(value?: string | null): string | null {
  try {
    if (value === null) guestStorage()?.removeItem(DEMO_RESULT)
    else if (value !== undefined) guestStorage()?.setItem(DEMO_RESULT, value)
    const saved = guestStorage()?.getItem(DEMO_RESULT)
    return saved && z.object({ jobId: z.string().min(1) }).safeParse(JSON.parse(saved)).success ? saved : null
  } catch { return null }
}
function read(key: string) { try { return storage()?.getItem(key) ?? null } catch { return null } }
function write(key: string, value: string | null) {
  try { if (value === null) storage()?.removeItem(key); else storage()?.setItem(key, value) } catch { /* Server jobs remain available in history. */ }
}

export function createServerWebsite(config: { fetch?: typeof fetch; delay?: () => Promise<void>; maxPolls?: number } = {}) {
  const client = createBackendClient({ baseUrl: "/api/backend", fetch: config.fetch })
  let csrf: string | null = null
  let user: LocalUser | null = null
  let guestMode = false
  let revision: string | null = null
  let locale: Locale = "en"
  let generation = 0
  let pendingGeneration = 0
  let outageLogout: { key?: string; digest?: string } | undefined
  let pendingLogout: { key?: string; proof: string | null; digest?: string } | null = null
  const delay = config.delay ?? (() => new Promise<void>(resolve => setTimeout(resolve, 1500)))
  async function request<T>(path: string, schema: z.ZodType<T>, method = "GET", body?: unknown, extra?: Record<string, string>) {
    const started = generation
    try {
      const value = await client.request(path, { method, body, headers: { ...(csrf ? { "X-CSRF-Token": csrf } : {}), ...extra }, validate: value => schema.parse(value) })
      if (started !== generation) throw new WebsiteServerError("session_changed")
      return value
    } catch (error) {
      if (started !== generation) throw new WebsiteServerError("session_changed")
      if (user && error instanceof BackendApiError && (error.status === 401 || error.code === "session_changed")) {
        if (error.code === "session_changed" || error.code === "portal_revoked") write(pendingKey(), null)
        if (error.status === 401) write("fitcheck.auth-change", crypto.randomUUID())
        reset()
        if (typeof window !== "undefined") window.dispatchEvent(new Event("fitcheck:session-ended"))
      }
      throw error
    }
  }
  function logoutNeedsRetry() {
    try { return Boolean(pendingLogout || guestStorage()?.getItem(LOGOUT_PENDING)) }
    catch { return Boolean(pendingLogout) }
  }
  function markLogout(attempt: { key?: string; digest?: string } | null) {
    try {
      if (attempt === null) guestStorage()?.removeItem(LOGOUT_PENDING)
      else guestStorage()?.setItem(LOGOUT_PENDING, JSON.stringify({ key: attempt.key, digest: attempt.digest }))
    } catch { /* The in-memory retry remains active. */ }
  }
  const logoutMarker = z.object({ key: z.string().optional(), digest: z.string().optional() })
  const localLogoutProof = () => request("v1/auth/csrf?logout=true", s.csrfSchema)
  async function logoutDigest(proof: string) {
    if (!crypto.subtle) return undefined
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(proof))
    return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("")
  }
  const pendingKey = () => `${PENDING_ANALYSIS}${user?.id ?? "guest"}`
  function sessionDetail(error: BackendApiError, code: string) {
    return error.details.find(detail => detail.code === code)?.location[0]
  }
  function reset() { generation++; csrf = null; user = null; revision = null; guestMode = false }
  const identityPath = (path: string) => guestMode ? `${path}?mode=guest` : path
  async function bootstrap() { return request("v1/auth/csrf", s.csrfSchema) }
  function setSession(session: z.infer<typeof s.sessionSchema>) {
    if (user && user.id !== session.user.id) {
      write(pendingKey(), null)
      generation++
      revision = null
    }
    csrf = session.csrfToken
    guestMode = false
    user = { ...session.user, email: session.user.email ?? "", name: session.user.email?.split("@")[0] ?? "FitCheck", createdAt: "" }
    return user
  }
  async function startPortalSignIn(selectedLocale?: Locale) {
    const bootstrapProof = (await bootstrap()).csrfToken
    return (await request("v1/auth/portal/start", z.object({ authorizeUrl: z.url() }), "POST",
      { returnPath: selectedLocale ? `/?entryLocale=${selectedLocale}` : "/" }, { "X-CSRF-Token": bootstrapProof })).authorizeUrl
  }
  async function retiredAuth(): Promise<never> {
    throw new WebsiteServerError("portal_sign_in_required")
  }
  async function poll(jobId: string) {
    const started = generation
    for (let i = 0; i < (config.maxPolls ?? 200); i++) {
      if (generation !== started) throw new WebsiteServerError("session_changed")
      const job = await request(identityPath(`v1/jobs/${encodeURIComponent(jobId)}`), s.jobStateSchema)
      if (generation !== started) throw new WebsiteServerError("session_changed")
      if (job.status === "failed") throw new WebsiteServerError(job.error.code)
      if (job.status === "succeeded") return job
      await delay()
    }
    throw new WebsiteServerError("poll_timeout")
  }
  function entry(resource: s.ServerAnalysisResource): WebHistoryEntry {
    return {
      id: resource.analysisId, userId: user?.id ?? "guest", profile: resource.snapshot.profile ?? null,
      profileRevision: resource.snapshot.profileRevision, profileChanged: resource.profileChanged, job: resource.snapshot.vacancy,
      analysis: resource.analysis, createdAt: resource.createdAt, applicationStatus: resource.applicationStatus,
      ...(resource.feedback ? { feedback: { ...resource.feedback, createdAt: resource.createdAt } } : {}),
    }
  }
  function draft(resource: z.infer<typeof s.draftResourceSchema>): VacancyDraft | null {
    if (!resource) return null
    return { ...resource.vacancy, ...(resource.rawSource !== undefined ? { rawSource: resource.rawSource } : {}), sourceMode: resource.vacancy.url ? "url" : "text", sourceUrl: resource.vacancy.url, updatedAt: new Date().toISOString() }
  }
  async function completed(jobId: string, receipt: string | null) {
    const key = pendingKey()
    const clear = () => {
      if (read(key) === receipt) write(key, null)
      if (!user && demoReceipt() === receipt) demoReceipt(null)
    }
    let job
    try { job = await poll(jobId) } catch (error) {
      if (error instanceof WebsiteServerError && error.code !== "poll_timeout" && error.code !== "session_changed" || error instanceof BackendApiError && [400, 403, 404, 410].includes(error.status)) clear()
      throw error
    }
    if (job.type !== "analysis") throw new WebsiteServerError("invalid_response")
    clear()
    if (!user) demoReceipt(JSON.stringify({ jobId }))
    return { analysis: job.result.analysis, entry: entry(job.result), jobId }
  }
  async function replayAdmission(key: string, receipt: string, saved: {key: string; body: unknown; jobId?: string}) {
    if (saved.jobId != null) return saved.jobId
    try {
      return (await request("v1/analysis-jobs", s.admissionSchema, "POST", saved.body, { "Idempotency-Key": saved.key })).jobId
    } catch (error) {
      // Only a definitive rejection can discard this admission proof. A newer
      // request, a transient failure or an admitted job keeps its own receipt.
      if (error instanceof BackendApiError && error.status === 400 && error.code === "invalid_request" && read(key) === receipt) write(key, null)
      throw error
    }
  }
  async function analyze(input: AnalysisRequest, guest = false, onRequest?: (requestId: string) => void) {
    const observeRequest = (id: string) => { try { onRequest?.(id) } catch { /* Telemetry cannot prevent admission. */ } }
    const started = generation
    // Persist the admission key before sending: a lost response retries the same job.
    const key = pendingKey()
    const existing = read(key)
    if (existing) {
      const saved = z.object({ key: z.string(), body: z.unknown(), jobId: z.string().optional() }).safeParse(JSON.parse(existing))
      if (saved.success) {
        observeRequest(saved.data.key)
        const jobId = await replayAdmission(key, existing, saved.data)
        return completed(jobId, existing)
      }
    }
    const body = guest ? { mode: "guest", vacancy: input.job, profile: input.profile, locale: input.locale }
      : { mode: "account", vacancy: input.job, profileRevision: revision, locale: input.locale }
    const pending = { key: crypto.randomUUID(), body }
    let receipt = JSON.stringify(pending)
    write(key, receipt)
    observeRequest(pending.key)
    try {
      const admitted = await request("v1/analysis-jobs", s.admissionSchema, "POST", body, { "Idempotency-Key": pending.key })
      if (generation !== started) throw new WebsiteServerError("session_changed")
      // A user may have started another task while admission was in flight.
      // The old request owns only its receipt, never the newer recovery record.
      if (read(key) === receipt) {
        receipt = JSON.stringify({ ...pending, jobId: admitted.jobId })
        write(key, receipt)
      }
      return await completed(admitted.jobId, receipt)
    } catch (error) {
      // Transport failures/timeouts retain admission proof for an explicit retry.
      if (read(key) === receipt && (error instanceof BackendApiError && error.status < 500 && error.code !== "portal_expired" && error.code !== "unauthenticated" || error instanceof WebsiteServerError && error.code !== "poll_timeout" && error.code !== "session_changed")) write(key, null)
      throw error
    }
  }
  async function loadHistory(cursor?: string | null, filters: Partial<HistoryFilters> = {}) {
    const params = new URLSearchParams({ limit: "100" })
    if (cursor) params.set("cursor", cursor)
    if (filters.applicationStatus) params.set("applicationStatus", filters.applicationStatus)
    if (filters.verdict) params.set("verdict", filters.verdict)
    const page = await request(`v1/history?${params}`, s.historyPageSchema)
    return { history: page.items.map(entry), historyCursor: page.nextCursor, suitableCount: page.suitableCount, currentVerdictThreshold: page.currentVerdictThreshold, historyUnavailable: false }
  }
  const repository: WebsiteRepository = {
    exportLocalData: id => createWebsiteRepository().exportLocalData(id),
    createUser: retiredAuth,
    authenticate: retiredAuth,
    async loadSnapshot(historyFilters) {
      if (logoutNeedsRetry()) return empty()
      let started = generation
      let session
      const hadUser = user !== null
      try { session = await request("v1/auth/session", s.sessionSchema) } catch (error) {
        if (error instanceof BackendApiError && error.status === 401) {
          if (error.code === "portal_revoked" && !hadUser) {
            const owner = z.uuid().safeParse(sessionDetail(error, "revoked_account"))
            if (owner.success) write(`${PENDING_ANALYSIS}${owner.data}`, null)
          }
          outageLogout = undefined
          reset()
          return empty()
        }
        if (error instanceof BackendApiError && error.status === 503) {
          const [fingerprint, accountId] = error.details.find(detail => detail.code === "logout_session_digest")?.location ?? []
          const digest = z.string().regex(/^[0-9a-f]{64}$/).safeParse(fingerprint)
          const account = z.uuid().safeParse(accountId)
          outageLogout = {
            key: account.success ? PENDING_ANALYSIS + account.data : undefined,
            digest: digest.success ? digest.data : undefined,
          }
        }
        throw error
      }
      outageLogout = undefined
      if (started !== generation) throw new WebsiteServerError("session_changed")
      setSession(session)
      started = generation
      if (!user!.emailVerified) return { ...empty(), user }
      const entryLocale = typeof window === "undefined" ? null : new URLSearchParams(location.search).get("entryLocale")
      if (entryLocale === "en" || entryLocale === "ru") {
        const url = new URL(location.href)
        url.searchParams.delete("entryLocale")
        history.replaceState(null, "", url)
      }
      const [profile, preferences, savedDraft, page] = await Promise.all([
        request("v1/profile", s.profileResourceSchema).catch(error => {
          if (error instanceof BackendApiError && error.code === "not_found") return null
          throw error
        }),
        request("v1/preferences", s.preferencesSchema), request("v1/draft", s.draftResourceSchema),
        loadHistory(null, historyFilters),
      ])
      if (started !== generation) throw new WebsiteServerError("session_changed")
      revision = profile?.revision ?? null
      locale = preferences.locale
      return { user, profile: profile?.profile ?? null, preferences: { userId: user!.id, ...preferences }, draft: draft(savedDraft), ...page }
    },
    async signOut() {
      if (!pendingLogout) {
        let marker: z.infer<typeof logoutMarker> | undefined
        try {
          marker = logoutMarker.parse(JSON.parse(guestStorage()?.getItem(LOGOUT_PENDING) ?? "null"))
        } catch { /* No recoverable marker from this tab. */ }
        const context = marker ?? (user || !outageLogout ? { key: pendingKey() } : outageLogout)
        pendingLogout = { ...context, proof: csrf }
        const attempt = pendingLogout
        reset()
        if (!marker && attempt.proof) attempt.digest = await logoutDigest(attempt.proof)
        markLogout(attempt)
      }
      const attempt = pendingLogout
      const logout = (proof: string) => request("v1/auth/logout", voidSchema, "POST", undefined, { "X-CSRF-Token": proof })
      if (attempt.proof) {
        try { await logout(attempt.proof) }
        catch (error) {
          if (!(error instanceof BackendApiError && error.status === 403)) throw error
          // Bootstrap authorization only works after the account cookie is gone.
          await logout((await bootstrap()).csrfToken)
        }
      } else if (attempt.digest) {
        const { csrfToken } = await localLogoutProof()
        if (await logoutDigest(csrfToken) === attempt.digest) await logout(csrfToken)
      }
      outageLogout = undefined
      if (attempt.key) write(attempt.key, null)
      pendingLogout = null
      markLogout(null)
      if (attempt.key === PENDING_ANALYSIS + "guest") {
        demoReceipt(null)
        guestStorage()?.removeItem("fitcheck.guest-csrf")
        guestStorage()?.removeItem("fitcheck.claim-key")
      }
      write("fitcheck.auth-change", crypto.randomUUID())
    },
    async saveLocale(_id, value) { await request("v1/preferences", s.preferencesSchema, "PUT", { locale: value }); locale = value },
    async saveProfile(_id, profile) {
      const resource = await request("v1/profile", s.profileResourceSchema, "PUT", { profile, expectedRevision: revision })
      revision = resource.revision
    },
    async saveDraft(_id, value) { await request("v1/draft", s.draftResourceSchema, "PUT", value ? { vacancy: draftToJob(value), locale, ...(value.rawSource !== undefined ? { rawSource: value.rawSource } : {}) } : null) },
    // Analysis publication is atomic on the server; clients never write a result.
    async addHistory() {},
    async saveFeedback(_id, id, feedback) {
      await request(`v1/analyses/${encodeURIComponent(id)}/feedback`, z.unknown(), "PUT", { correctedScore: feedback.correctedScore, ...(feedback.note ? { note: feedback.note } : {}) })
    },
    async clearHistory() { await request("v1/history", voidSchema, "DELETE") },
    async deleteUser() {
      await request("v1/me", voidSchema, "DELETE", { confirm: true })
      write(pendingKey(), null); reset()
    },
  }
  const api: WebsiteApi = {
    async extractVacancy(url) {
      const resource = await request(identityPath("v1/extractions"), z.object({ vacancy: s.serverVacancySchema }), "POST", { type: "url", url })
      return { ...resource.vacancy, sourceMode: "url", sourceUrl: url, updatedAt: new Date().toISOString() }
    },
    async extractVacancyText(text) {
      const resource = await request(identityPath("v1/extractions"), z.object({ vacancy: s.serverVacancySchema }), "POST", { type: "text", text })
      return { ...resource.vacancy, sourceMode: "text", rawSource: text, updatedAt: new Date().toISOString() }
    },
    analyzeVacancy: async input => (await analyze(input)).analysis,
    analyzeVacancyWithContext: input => analyze(input),
    async suggestSkills(input) {
      const admitted = await request(identityPath("v1/skill-suggestion-jobs"), s.admissionSchema, "POST", input, { "Idempotency-Key": crypto.randomUUID() })
      const job = await poll(admitted.jobId)
      if (job.type !== "skill_suggestions") throw new WebsiteServerError("invalid_response")
      return job.skills
    },
  }
  return {
    repository, api,
    startPortalSignIn,
    logoutNeedsRetry,
    hasOutageLogoutTarget: () => Boolean(outageLogout?.digest || user && csrf),
    invalidateSession() { reset() },
    authConfig: () => client.request("v1/auth/config", {
      validate: value => z.object({ guestEnabled: z.boolean() }).parse(value),
    }),
    hasPendingAnalysis: () => Boolean(read(pendingKey()) ?? (!user ? demoReceipt() : null)),
    async resumeAnalysis() {
      const key = pendingKey()
      const value = read(key) ?? (!user ? demoReceipt() : null)
      if (!value) return null
      const saved = JSON.parse(value)
      const jobId = await replayAdmission(key, value, saved)
      return completed(jobId, value)
    },
    forgetPendingAnalysis() { pendingGeneration++; write(pendingKey(), null); if (!user) demoReceipt(null) },
    loadHistory,
    async saveVerdictThreshold(verdictThreshold: number) {
      await request("v1/preferences", s.preferencesSchema, "PUT", { verdictThreshold })
    },
    async setApplicationStatus(id: string, applicationStatus: NonNullable<WebHistoryEntry["applicationStatus"]>) {
      await request(`v1/analyses/${encodeURIComponent(id)}/application-status`, z.unknown(), "PUT", { applicationStatus })
    },
    async reanalyze(id: string) {
      const started = pendingGeneration
      const key = pendingKey()
      const previous = read(key)
      const admitted = await request(`v1/analyses/${encodeURIComponent(id)}/reanalyses`, s.admissionSchema, "POST", {}, { "Idempotency-Key": crypto.randomUUID() })
      const receipt = JSON.stringify({ jobId: admitted.jobId })
      if (started === pendingGeneration && read(key) === previous) write(key, receipt)
      return completed(admitted.jobId, receipt)
    },
    async createGuest() {
      reset(); csrf = (await bootstrap()).csrfToken
      const session = await request("v1/guest-sessions", s.csrfSchema, "POST")
      if (guestStorage()?.getItem("fitcheck.guest-csrf") !== session.csrfToken) demoReceipt(null)
      csrf = session.csrfToken
      guestMode = true
      guestStorage()?.setItem("fitcheck.guest-csrf", csrf)
    },
    analyzeGuest: (input: AnalysisRequest, onRequest?: (requestId: string) => void) => analyze(input, true, onRequest),
    hasGuestClaim: () => Boolean(guestStorage()?.getItem("fitcheck.guest-csrf")),
    async claimGuest() {
      const guestCsrf = guestStorage()?.getItem("fitcheck.guest-csrf")
      if (!guestCsrf) return
      let key = guestStorage()?.getItem("fitcheck.claim-key")
      if (!key) { key = crypto.randomUUID(); guestStorage()?.setItem("fitcheck.claim-key", key) }
      await request("v1/guest-claims", z.object({ claimedCount: z.number(), profileImported: z.boolean() }), "POST", {}, { "X-Guest-CSRF-Token": guestCsrf, "Idempotency-Key": key })
      guestStorage()?.removeItem("fitcheck.guest-csrf"); guestStorage()?.removeItem("fitcheck.claim-key")
      write("fitcheck.pending-analysis.guest", null); demoReceipt(null)
    },
    async importLocal(email: string, password: string) {
      const legacy = createWebsiteRepository()
      const selected = await legacy.authenticate(email, password)
      const started = generation
      const batches = batchLocalExport(await legacy.exportLocalData(selected.id), 900_000)
      const total = { importedCount: 0, skippedCount: 0, conflictCount: 0, invalidCount: 0 }
      for (const body of batches) {
        if (started !== generation) throw new WebsiteServerError("session_changed")
        const fingerprint = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(body))))).map(v => v.toString(16).padStart(2, "0")).join("")
        const admitted = await request("v1/import-jobs", z.object({ importId: z.string() }), "POST", body, { "Idempotency-Key": `website-import-${fingerprint}` })
        let finished = false
        for (let i = 0; i < (config.maxPolls ?? 200); i++) {
          if (started !== generation) throw new WebsiteServerError("session_changed")
          const state = await request(`v1/import-jobs/${admitted.importId}`, s.importStateSchema)
          if (state.status === "failed") throw new WebsiteServerError(state.error?.code ?? "import_failed")
          if (state.status === "succeeded" && state.report) {
            for (const field of ["importedCount", "skippedCount", "conflictCount", "invalidCount"] as const) total[field] += state.report[field]
            finished = true; break
          }
          await delay()
        }
        if (!finished) throw new WebsiteServerError("poll_timeout")
      }
      return total
    },
  }
}
export type ServerWebsite = ReturnType<typeof createServerWebsite>
