import { createHash } from "node:crypto"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { defaultProfile, detectedJob, goAnalysis } from "@/lib/mock-data"
import { BackendApiError } from "@/lib/backend/client"
import { createServerWebsite } from "./server"

const resource = {
  analysisId: "analysis-1", createdAt: "2026-10-19T10:00:00Z", analysis: goAnalysis,
  snapshot: { profileRevision: "2", profile: defaultProfile, vacancy: detectedJob }, applicationStatus: "not_applied",
}
const input = { profile: defaultProfile, job: detectedJob, locale: "en" as const, memory: [] }
const error = (status: number, code: string, details: BackendApiError["details"] = []) => Response.json({ error: { code, message: code, details } }, { status })

function harness() {
  let account = "a"
  let verified = true
  const calls: { path: string; guest: boolean; method: string; headers: Headers; body: unknown }[] = []
  const overrides = new Map<string, () => Response | Promise<Response>>()
  const fetcher = vi.fn(async (url: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const guest = String(url).endsWith("?mode=guest")
    const path = String(url).replace("/api/backend/", "").replace(/\?mode=guest$/, "")
    calls.push({ path, guest, method: init?.method ?? "GET", headers: new Headers(init?.headers), body: init?.body ? JSON.parse(String(init.body)) : undefined })
    if (overrides.has(path)) return overrides.get(path)!()
    if (path === "v1/auth/session") return Response.json({ user: { id: account, email: `${account}@example.com`, emailVerified: verified }, csrfToken: `csrf-${account}` })
    if (path === "v1/auth/portal/start") return Response.json({ authorizeUrl: "https://portal.example/en/backend/authorize" })
    if (path === "v1/auth/csrf") return Response.json({ csrfToken: "bootstrap" })
    if (path === "v1/profile") return Response.json({ profile: defaultProfile, revision: "2" })
    if (path === "v1/preferences") return Response.json({ locale: "ru" })
    if (path === "v1/draft") return Response.json(null)
    if (path.startsWith("v1/history")) return Response.json({ items: account === "a" ? [resource] : [], currentVerdictThreshold: 70, hasMore: false, nextCursor: null })
    if (path === "v1/analysis-jobs") return Response.json({ jobId: "job-1" }, { status: 202 })
    if (path === "v1/jobs/job-1") return Response.json({ jobId: "job-1", type: "analysis", status: "succeeded", analysisId: "analysis-1", result: resource })
    if (path === "v1/auth/logout") return new Response(null, { status: 204 })
    if (path === "v1/guest-sessions") return Response.json({ csrfToken: "guest-proof" })
    if (path === "v1/guest-claims") return Response.json({ claimedCount: 1, profileImported: false })
    throw new Error(`Unexpected request: ${path}`)
  })
  const server = () => createServerWebsite({ fetch: fetcher, delay: async () => {}, maxPolls: 2 })
  return { server, calls, overrides, setAccount: (id: string) => { account = id }, setVerified: (value: boolean) => { verified = value } }
}

beforeEach(() => { localStorage.clear(); sessionStorage.clear() })

describe("server website", () => {
  it("saves only the threshold while a locale update is pending", async () => {
    const h = harness()
    const server = h.server()
    await server.repository.loadSnapshot()
    let release!: () => void
    const localeResponse = new Promise<Response>(resolve => {
      release = () => resolve(Response.json({ locale: "en", verdictThreshold: 70 }))
    })
    h.overrides.set("v1/preferences", () => localeResponse)
    const localeSave = server.repository.saveLocale("a", "en")
    h.overrides.set("v1/preferences", () => Response.json({ locale: "en", verdictThreshold: 90 }))
    try {
      await server.saveVerdictThreshold(90)
      expect(h.calls.filter(call => call.path === "v1/preferences" && call.method === "PUT").map(call => call.body))
        .toEqual([{ locale: "en" }, { verdictThreshold: 90 }])
    } finally {
      release()
      await localeSave
    }
  })

  it("does not attach a late reanalysis admission to a new task", async () => {
    const h = harness(); const server = h.server(); await server.repository.loadSnapshot()
    let release!: (response: Response) => void
    const admission = new Promise<Response>(resolve => { release = resolve })
    let started!: () => void
    const reached = new Promise<void>(resolve => { started = resolve })
    h.overrides.set("v1/analyses/analysis-1/reanalyses", () => { started(); return admission })
    const previous = server.reanalyze("analysis-1")
    await reached
    server.forgetPendingAnalysis()
    h.overrides.set("v1/analysis-jobs", () => Response.json({ jobId: "job-2" }, { status: 202 }))
    h.overrides.set("v1/jobs/job-2", () => Response.json({ jobId: "job-2", type: "analysis", status: "running" }))
    await expect(server.api.analyzeVacancy(input)).rejects.toMatchObject({ code: "poll_timeout" })
    release(Response.json({ jobId: "job-1" }, { status: 202 }))
    await previous
    h.overrides.set("v1/jobs/job-2", () => Response.json({ jobId: "job-2", type: "analysis", status: "succeeded", analysisId: "analysis-2", result: { ...resource, analysisId: "analysis-2" } }))
    expect((await server.resumeAnalysis())?.entry.id).toBe("analysis-2")
  })
  it.each([false, true])("keeps the next task admission when an abandoned request settles (admitting: %s)", async admitting => {
    const h = harness(); const server = h.server(); await server.repository.loadSnapshot()
    let release!: (response: Response) => void
    const pending = new Promise<Response>(resolve => { release = resolve })
    let started!: () => void
    const reached = new Promise<void>(resolve => { started = resolve })
    h.overrides.set(admitting ? "v1/analysis-jobs" : "v1/jobs/job-1", () => { started(); return pending })
    const first = server.api.analyzeVacancyWithContext!(input)
    await reached
    server.forgetPendingAnalysis()
    h.overrides.set("v1/analysis-jobs", () => Response.json({ jobId: "job-2" }, { status: 202 }))
    h.overrides.set("v1/jobs/job-2", () => Response.json({ jobId: "job-2", type: "analysis", status: "running" }))
    await expect(server.api.analyzeVacancy(input)).rejects.toMatchObject({ code: "poll_timeout" })
    h.overrides.delete("v1/jobs/job-1")
    release(admitting ? Response.json({ jobId: "job-1" }, { status: 202 }) : Response.json({ jobId: "job-1", type: "analysis", status: "succeeded", analysisId: "analysis-1", result: resource }))
    await first
    expect(server.hasPendingAnalysis()).toBe(true)
    h.overrides.set("v1/jobs/job-2", () => Response.json({ jobId: "job-2", type: "analysis", status: "succeeded", analysisId: "analysis-2", result: { ...resource, analysisId: "analysis-2" } }))
    expect((await server.resumeAnalysis())?.entry.id).toBe("analysis-2")
    expect(h.calls.filter(call => call.path === "v1/analysis-jobs")).toHaveLength(2)
  })
  it("keeps both history filters during snapshot refresh and pagination, and omits them on reset", async () => {
    const h = harness(); const server = h.server()
    const saved = { ...resource, analysisId: "filtered", analysis: { ...goAnalysis, score: 40, status: "NO_GO" }, applicationStatus: "applied" }
    h.overrides.set("v1/history?limit=100&applicationStatus=applied&verdict=NO_GO", () => Response.json({ items: [saved], currentVerdictThreshold: 70, hasMore: true, nextCursor: "next+/=" }))
    const filters = { applicationStatus: "applied" as const, verdict: "NO_GO" as const }
    const snapshot = await server.repository.loadSnapshot(filters)
    expect(snapshot.history.map(entry => entry.id)).toEqual(["filtered"])
    expect(snapshot.historyCursor).toBe("next+/=")
    await server.loadHistory("next+/=", filters)
    const query = new URLSearchParams(h.calls.at(-1)!.path.split("?")[1])
    expect(Object.fromEntries(query)).toEqual({ limit: "100", cursor: "next+/=", applicationStatus: "applied", verdict: "NO_GO" })
    expect((await server.loadHistory(null, { applicationStatus: "", verdict: "" })).history.map(entry => entry.id)).toEqual(["analysis-1"])
    expect(h.calls.at(-1)!.path).toBe("v1/history?limit=100")
  })
  it("starts Portal sign-in using bootstrap CSRF and a local return path", async () => {
    const h = harness()
    expect(await h.server().startPortalSignIn()).toBe("https://portal.example/en/backend/authorize")
    const start = h.calls.find(call => call.path === "v1/auth/portal/start")!
    expect(start.headers.get("x-csrf-token")).toBe("bootstrap")
    expect(start.body).toEqual({ returnPath: "/" })
  })

  it("restores server profile/history on a second browser and isolates the next account after logout", async () => {
    const h = harness(); const first = h.server(); const second = h.server()
    expect((await first.repository.loadSnapshot()).history[0].id).toBe("analysis-1")
    expect((await second.repository.loadSnapshot()).history[0].profileRevision).toBe("2")
    await first.repository.signOut(); h.setAccount("b")
    const loaded = await first.repository.loadSnapshot()
    expect(loaded.user?.id).toBe("b"); expect(loaded.history).toEqual([])
    await first.repository.saveProfile("a", defaultProfile)
    const mutation = h.calls.at(-1)!
    expect(mutation.body).toEqual({ expectedRevision: "2", profile: defaultProfile })
    expect(mutation.headers.get("x-csrf-token")).toBe("csrf-b")
  })

  it("does not read protected resources until email is verified", async () => {
    const h = harness(); h.setVerified(false)
    const loaded = await h.server().repository.loadSnapshot()
    expect(loaded.user?.emailVerified).toBe(false)
    expect(h.calls.map(c => c.path)).toEqual(["v1/auth/session"])
  })

  it("publishes the server result id, freezes the server profile revision and never writes client history", async () => {
    const h = harness(); const server = h.server(); await server.repository.loadSnapshot()
    const result = await server.api.analyzeVacancyWithContext!(input)
    expect(result.entry?.id).toBe("analysis-1")
    expect(h.calls.find(c => c.path === "v1/analysis-jobs")!.body).toEqual({ mode: "account", profileRevision: "2", vacancy: detectedJob, locale: "en" })
    const count = h.calls.length; await server.repository.addHistory(result.entry!)
    expect(h.calls).toHaveLength(count)
  })

  it("retains the saved backend threshold for both history and completed jobs", async () => {
    const h = harness(); const server = h.server()
    const saved = { ...resource, analysis: { ...goAnalysis, status: "NO_GO", verdictThreshold: 90 } }
    h.overrides.set("v1/history?limit=100", () => Response.json({ items: [saved], currentVerdictThreshold: 70, hasMore: false, nextCursor: null }))
    h.overrides.set("v1/jobs/job-1", () => Response.json({ jobId: "job-1", type: "analysis", status: "succeeded", analysisId: saved.analysisId, result: saved }))
    expect((await server.repository.loadSnapshot()).history[0].analysis).toMatchObject({ score: 82, status: "NO_GO", verdictThreshold: 90 })
    const result = await server.api.analyzeVacancyWithContext!(input)
    expect(result.entry?.analysis).toMatchObject({ score: 82, status: "NO_GO", verdictThreshold: 90 })
  })

  it("preserves the server fit condition through history and completed analysis", async () => {
    const h = harness(); const server = h.server()
    const fitCondition = "Suitable if you can cover the client's US working hours"
    const saved = { ...resource, analysis: { ...goAnalysis, fitCondition } }
    h.overrides.set("v1/history?limit=100", () => Response.json({ items: [saved], currentVerdictThreshold: 70, hasMore: false, nextCursor: null }))
    h.overrides.set("v1/jobs/job-1", () => Response.json({ jobId: "job-1", type: "analysis", status: "succeeded", analysisId: saved.analysisId, result: saved }))
    expect((await server.repository.loadSnapshot()).history[0].analysis.fitCondition).toBe(fitCondition)
    expect((await server.api.analyzeVacancyWithContext!(input)).entry?.analysis.fitCondition).toBe(fitCondition)
  })

  it.each([true, false, null])("preserves the server profile change state %s in history and completed jobs", async profileChanged => {
    const h = harness(); const server = h.server()
    const saved = { ...resource, profileChanged, currentProfileRevision: "3" }
    h.overrides.set("v1/history?limit=100", () => Response.json({ items: [saved], currentVerdictThreshold: 70, hasMore: false, nextCursor: null }))
    h.overrides.set("v1/jobs/job-1", () => Response.json({ jobId: "job-1", type: "analysis", status: "succeeded", analysisId: saved.analysisId, result: saved }))
    expect((await server.repository.loadSnapshot()).history[0]).toMatchObject({ profileRevision: "2", profileChanged })
    expect((await server.loadHistory()).history[0]).toMatchObject({ profileRevision: "2", profileChanged })
    expect((await server.api.analyzeVacancyWithContext!(input)).entry).toMatchObject({ profileRevision: "2", profileChanged })
  })

  it("resumes an admitted job after reload without sending a second admission", async () => {
    const h = harness(); const first = h.server(); await first.repository.loadSnapshot()
    h.overrides.set("v1/jobs/job-1", () => Response.json({ jobId: "job-1", type: "analysis", status: "running" }))
    await expect(first.api.analyzeVacancy(input)).rejects.toMatchObject({ code: "poll_timeout" })
    h.overrides.delete("v1/jobs/job-1")
    const second = h.server(); await second.repository.loadSnapshot()
    expect((await second.resumeAnalysis())?.entry.id).toBe("analysis-1")
    expect(h.calls.filter(c => c.path === "v1/analysis-jobs")).toHaveLength(1)
    expect(second.hasPendingAnalysis()).toBe(false)
  })

  it("reuses the admission key when the server accepted a request but its response was lost", async () => {
    const h = harness(); const server = h.server(); await server.repository.loadSnapshot()
    h.overrides.set("v1/analysis-jobs", () => { throw new Error("response lost") })
    await expect(server.api.analyzeVacancy(input)).rejects.toMatchObject({ reason: "network" })
    h.overrides.delete("v1/analysis-jobs")
    await server.resumeAnalysis()
    const starts = h.calls.filter(c => c.path === "v1/analysis-jobs")
    expect(starts[0].headers.get("idempotency-key")).toBe(starts[1].headers.get("idempotency-key"))
  })

  it("clears terminal job failure and lets the next attempt use a new key", async () => {
    const h = harness(); const server = h.server(); await server.repository.loadSnapshot()
    h.overrides.set("v1/jobs/job-1", () => Response.json({ jobId: "job-1", type: "analysis", status: "failed", error: { code: "upstream" } }))
    await expect(server.api.analyzeVacancy(input)).rejects.toMatchObject({ code: "upstream" })
    expect(server.hasPendingAnalysis()).toBe(false)
  })

  it("surfaces quota and revision conflicts instead of overwriting or retrying a mutation", async () => {
    const h = harness(); const server = h.server(); await server.repository.loadSnapshot()
    h.overrides.set("v1/analysis-jobs", () => error(429, "quota_exceeded"))
    await expect(server.api.analyzeVacancy(input)).rejects.toBeInstanceOf(BackendApiError)
    expect(server.hasPendingAnalysis()).toBe(false)
    h.overrides.set("v1/profile", () => error(409, "profile_revision_conflict"))
    await expect(server.repository.saveProfile("a", defaultProfile)).rejects.toMatchObject({ code: "profile_revision_conflict" })
  })

  it("preserves the guest proof after Portal sign-in, and claims with both CSRF proofs", async () => {
    const h = harness(); const server = h.server()
    await server.createGuest()
    const demo = await server.analyzeGuest(input)
    expect(demo.entry.userId).toBe("guest")
    await server.repository.loadSnapshot()
    await server.claimGuest()
    const claim = h.calls.find(c => c.path === "v1/guest-claims")!
    expect(claim.headers.get("x-csrf-token")).toBe("csrf-a")
    expect(claim.headers.get("x-guest-csrf-token")).toBe("guest-proof")
    expect(server.hasGuestClaim()).toBe(false)
  })

  it("does not invent a profile for imported analyses with an absent snapshot", async () => {
    const h = harness()
    h.overrides.set("v1/history?limit=100", () => Response.json({ items: [{ ...resource, snapshot: { ...resource.snapshot, profileRevision: null, profile: null } }], currentVerdictThreshold: 70, hasMore: false, nextCursor: null }))
    expect((await h.server().repository.loadSnapshot()).history[0].profile).toBeNull()
  })

  it("preserves extraction metadata through review, draft persistence and admission", async () => {
    const { vacancyDraftSchema } = await import("./schemas")
    const h = harness(); const server = h.server(); await server.repository.loadSnapshot()
    const draft = vacancyDraftSchema.parse({ ...detectedJob, id: "metadata", sourceMode: "url", sourceUrl: "https://example.com/task", proposalCount: 248, averageBid: 50, averageBidCurrency: "USD", provenance: { proposalCount: "html" }, updatedAt: "2026-10-19T10:00:00Z" })
    await server.repository.saveDraft("a", draft)
    expect(h.calls.at(-1)!.body).toMatchObject({ vacancy: { proposalCount: 248, averageBid: 50, provenance: { proposalCount: "html" } } })
  })

  it("discards an in-flight old-account result if another session is loaded", async () => {
    const h = harness(); const server = h.server(); await server.repository.loadSnapshot()
    let complete!: (value: Response) => void
    h.overrides.set("v1/jobs/job-1", () => new Promise<Response>(resolve => { complete = resolve }))
    const pending = server.api.analyzeVacancy(input)
    const rejected = expect(pending).rejects.toMatchObject({ code: "session_changed" })
    await vi.waitFor(() => expect(complete).toBeTypeOf("function"))
    h.setAccount("b"); await server.repository.loadSnapshot()
    complete(Response.json({ jobId: "job-1", type: "analysis", status: "succeeded", analysisId: resource.analysisId, result: resource }))
    await rejected
  })

  it("rejects malformed successful responses before rendering a result", async () => {
    const h = harness(); const server = h.server(); await server.repository.loadSnapshot()
    h.overrides.set("v1/jobs/job-1", () => Response.json({ type: "analysis", status: "succeeded", result: { analysis: { score: 100 } } }))
    await expect(server.api.analyzeVacancy(input)).rejects.toMatchObject({ reason: "invalid_response" })
  })
})

it('exposes the stable guest request key before admission, reuses it after transport loss and returns job context', async () => {
  const h = harness(); const server = h.server(); await server.createGuest()
  const requested = vi.fn()
  h.overrides.set('v1/analysis-jobs', () => { throw new TypeError('lost response') })
  await expect(server.analyzeGuest(input, requested)).rejects.toThrow()
  expect(requested).toHaveBeenCalledOnce()
  const key = requested.mock.calls[0][0]
  expect(key).toMatch(/^[0-9a-f-]{36}$/)
  h.overrides.delete('v1/analysis-jobs')
  const result = await server.analyzeGuest(input, requested)
  expect(requested.mock.calls[1][0]).toBe(key)
  expect(h.calls.filter(c => c.path === 'v1/analysis-jobs').every(c => c.headers.get('idempotency-key') === key)).toBe(true)
  expect(result.jobId).toBe('job-1')
})

it('guest observation callback failure cannot block an analysis', async () => {
  const h = harness(); const server = h.server(); await server.createGuest()
  expect((await server.analyzeGuest(input, () => { throw new Error('telemetry failed') })).entry.id).toBe('analysis-1')
})

it('reopens a completed demo by its stable job ID after reload without another admission', async () => {
  const h = harness(); const first = h.server(); await first.createGuest()
  await first.analyzeGuest(input)
  const second = h.server(); await second.createGuest()
  expect(second.hasPendingAnalysis()).toBe(true)
  expect((await second.resumeAnalysis())?.jobId).toBe('job-1')
  expect(h.calls.filter(c => c.path === 'v1/analysis-jobs')).toHaveLength(1)
})

it('does not restore a completed demo into a different guest session', async () => {
  const h = harness(); const first = h.server(); await first.createGuest(); await first.analyzeGuest(input)
  h.overrides.set('v1/guest-sessions', () => Response.json({ csrfToken: 'different-guest' }))
  const second = h.server(); await second.createGuest()
  expect(second.hasPendingAnalysis()).toBe(false)
})

it('recovers a completed legacy demo from the pending body when admission response was lost', async () => {
  const h = harness(); const server = h.server(); await server.createGuest()
  const profile = {...defaultProfile, skills: defaultProfile.skills.slice(0, 2), preferredRate: 0}
  const body = {mode: 'guest', profile, vacancy: detectedJob, locale: 'en'}
  localStorage.setItem('fitcheck.pending-analysis.guest', JSON.stringify({key: 'legacy-demo-key', body}))
  h.overrides.set('v1/jobs/job-1', () => Response.json({jobId: 'job-1', type: 'analysis', status: 'succeeded', analysisId: 'analysis-1', result: {...resource, snapshot: {...resource.snapshot, profile}}}))
  const result = await server.resumeAnalysis()
  expect(result?.entry.profile).toEqual(profile)
  const admission = h.calls.find(call => call.path === 'v1/analysis-jobs')!
  expect(admission.body).toEqual(body)
  expect(admission.headers.get('idempotency-key')).toBe('legacy-demo-key')
})

it.each(['resume', 'analyze'] as const)('discards a definitively rejected legacy receipt during %s and accepts corrected input', async path => {
  const h = harness(); const server = h.server(); await server.createGuest()
  const body = {mode: 'guest', profile: {...defaultProfile, skills: defaultProfile.skills.slice(0, 2), preferredRate: 0}, vacancy: detectedJob, locale: 'en'}
  localStorage.setItem('fitcheck.pending-analysis.guest', JSON.stringify({key: 'legacy-never-admitted', body}))
  h.overrides.set('v1/analysis-jobs', () => error(400, 'invalid_request'))
  await expect(path === 'resume' ? server.resumeAnalysis() : server.analyzeGuest(input)).rejects.toMatchObject({code: 'invalid_request'})
  expect(server.hasPendingAnalysis()).toBe(false)
  h.overrides.delete('v1/analysis-jobs')
  expect((await server.analyzeGuest(input)).entry.id).toBe('analysis-1')
  const admissions = h.calls.filter(call => call.path === 'v1/analysis-jobs')
  expect(admissions).toHaveLength(2)
  expect(admissions[0].headers.get('idempotency-key')).toBe('legacy-never-admitted')
  expect(admissions[1].headers.get('idempotency-key')).not.toBe('legacy-never-admitted')
  expect(admissions[1].body).toMatchObject({profile: defaultProfile})
})

it.each(['resume', 'analyze'] as const)('retains the exact replay proof through transient failures during %s', async path => {
  const h = harness(); const server = h.server(); await server.createGuest()
  const body = {mode: 'guest', profile: defaultProfile, vacancy: detectedJob, locale: 'en'}
  const receipt = JSON.stringify({key: 'accepted-response-may-be-lost', body})
  localStorage.setItem('fitcheck.pending-analysis.guest', receipt)
  for (const fail of [() => { throw new TypeError('network failure') }, () => error(503, 'service_unavailable'), () => error(429, 'quota_exceeded')]) {
    h.overrides.set('v1/analysis-jobs', fail)
    await expect(path === 'resume' ? server.resumeAnalysis() : server.analyzeGuest(input)).rejects.toThrow()
    expect(localStorage.getItem('fitcheck.pending-analysis.guest')).toBe(receipt)
  }
  h.overrides.delete('v1/analysis-jobs')
  expect((await server.resumeAnalysis())?.entry.id).toBe('analysis-1')
  const admissions = h.calls.filter(call => call.path === 'v1/analysis-jobs')
  expect(admissions).toHaveLength(4)
  expect(admissions.every(call => call.headers.get('idempotency-key') === 'accepted-response-may-be-lost')).toBe(true)
})

it.each(['resume', 'analyze'] as const)('does not erase a newer receipt when the old %s replay is rejected', async path => {
  const h = harness(); const server = h.server(); await server.createGuest()
  const body = {mode: 'guest', profile: defaultProfile, vacancy: detectedJob, locale: 'en'}
  localStorage.setItem('fitcheck.pending-analysis.guest', JSON.stringify({key: 'old-key', body}))
  let release!: (response: Response) => void
  const delayed = new Promise<Response>(resolve => { release = resolve })
  h.overrides.set('v1/analysis-jobs', () => delayed)
  const replay = path === 'resume' ? server.resumeAnalysis() : server.analyzeGuest(input)
  const rejected = expect(replay).rejects.toMatchObject({code: 'invalid_request'})
  const newer = JSON.stringify({key: 'new-key', body: {...body, locale: 'ru'}})
  localStorage.setItem('fitcheck.pending-analysis.guest', newer)
  release(error(400, 'invalid_request'))
  await rejected
  expect(localStorage.getItem('fitcheck.pending-analysis.guest')).toBe(newer)
  h.overrides.delete('v1/analysis-jobs')
  expect((await server.resumeAnalysis())?.entry.id).toBe('analysis-1')
  expect(h.calls.filter(call => call.path === 'v1/analysis-jobs').at(-1)?.headers.get('idempotency-key')).toBe('new-key')
})

it("loads public guest configuration when the unauthenticated session resolves first", async () => {
  const h = harness()
  h.overrides.set("v1/auth/session", () => error(401, "unauthenticated"))
  let resolve!: (response: Response) => void
  h.overrides.set("v1/auth/config", () => new Promise<Response>(done => { resolve = done }))
  const server = h.server()
  const config = server.authConfig()
  expect((await server.repository.loadSnapshot()).user).toBeNull()
  resolve(Response.json({ guestEnabled: true }))
  await expect(config).resolves.toEqual({ guestEnabled: true })
})

it("keeps logout retryable with the original session proof after a failed POST", async () => {
  const h = harness()
  const server = h.server()
  await server.repository.loadSnapshot()
  h.overrides.set("v1/auth/logout", () => { throw new Error("offline") })
  await expect(server.repository.signOut()).rejects.toThrow()
  expect(server.logoutNeedsRetry()).toBe(true)
  expect((await server.repository.loadSnapshot()).user).toBeNull()
  h.overrides.delete("v1/auth/logout")
  await server.repository.signOut()
  expect(h.calls.filter(call => call.path === "v1/auth/logout").map(call => call.headers.get("x-csrf-token"))).toEqual(["csrf-a", "csrf-a"])
  expect(server.logoutNeedsRetry()).toBe(false)
})

it.each(["portal_revoked", "portal_expired", "unauthenticated"])("notifies other tabs after %s", async code => {
  const h = harness()
  const server = h.server()
  await server.repository.loadSnapshot()
  const key = "fitcheck.pending-analysis.a"
  localStorage.setItem(key, "pending")
  h.overrides.set("v1/profile", () => error(401, code))
  await expect(server.repository.saveProfile("a", defaultProfile)).rejects.toMatchObject({ code })
  expect(localStorage.getItem(key)).toBe(code === "portal_revoked" ? null : "pending")
  const marker = localStorage.getItem("fitcheck.auth-change")
  expect(marker).toBeTruthy()
  h.overrides.set("v1/auth/session", () => error(401, code))
  expect((await h.server().repository.loadSnapshot()).user).toBeNull()
  expect(localStorage.getItem("fitcheck.auth-change")).toBe(marker)
})

it("polls only when guest skill suggestions were admitted", async () => {
  const h = harness()
  const server = h.server()
  const input = { specialization: "Developer", locale: "en" as const }
  await server.createGuest()
  h.overrides.set("v1/skill-suggestion-jobs", () => error(429, "quota_exhausted"))
  await expect(server.api.suggestSkills(input)).rejects.toMatchObject({ status: 429 })
  expect(h.calls.some(call => call.path.startsWith("v1/jobs/"))).toBe(false)

  h.overrides.set("v1/skill-suggestion-jobs", () => Response.json({ jobId: "suggestions" }, { status: 202 }))
  h.overrides.set("v1/jobs/suggestions", () =>
    Response.json({ jobId: "suggestions", type: "skill_suggestions", status: "succeeded", skills: ["TypeScript"] }))
  await expect(server.api.suggestSkills(input)).resolves.toEqual(["TypeScript"])
  expect(h.calls.filter(call => ["v1/skill-suggestion-jobs", "v1/jobs/suggestions"].includes(call.path)).every(call => call.guest)).toBe(true)
})


it.each(["portal_revoked", "portal_expired"])("scopes pending account cleanup after startup %s", async code => {
  const h = harness()
  const owner = "e1546255-0c15-4605-a004-dd23c1a8cd08"
  const key = `fitcheck.pending-analysis.${owner}`
  localStorage.setItem(key, "pending")
  localStorage.setItem("fitcheck.pending-analysis.other-account", "other")
  localStorage.setItem("fitcheck.pending-analysis.guest", "demo")
  h.overrides.set("v1/auth/session", () => error(401, code, [{ code: "revoked_account", location: [owner] }]))
  expect((await h.server().repository.loadSnapshot()).user).toBeNull()
  expect(localStorage.getItem(key)).toBe(code === "portal_revoked" ? null : "pending")
  expect(localStorage.getItem("fitcheck.pending-analysis.other-account")).toBe("other")
  expect(localStorage.getItem("fitcheck.pending-analysis.guest")).toBe("demo")
})

it("keeps an admitted job receipt when the browser drops the session cookie", async () => {
  const h = harness()
  const server = h.server()
  await server.repository.loadSnapshot()
  h.overrides.set("v1/jobs/job-1", () => error(401, "unauthenticated"))
  await expect(server.api.analyzeVacancy(input)).rejects.toMatchObject({ code: "unauthenticated" })
  expect(JSON.parse(localStorage.getItem("fitcheck.pending-analysis.a")!)).toMatchObject({ jobId: "job-1" })
  h.overrides.delete("v1/jobs/job-1")
  await server.repository.loadSnapshot()
  expect((await server.resumeAnalysis())?.jobId).toBe("job-1")
  expect(h.calls.filter(call => call.path === "v1/analysis-jobs")).toHaveLength(1)
})

it.each([false, true])("outage logout retry checks the original session (replacement=%s)", async replacement => {
  const h = harness()
  const server = h.server()
  const digest = createHash("sha256").update("csrf-a").digest("hex")
  h.overrides.set("v1/auth/session", () => error(503, "service_unavailable", [{ code: "logout_session_digest", location: [digest] }]))
  await expect(server.repository.loadSnapshot()).rejects.toMatchObject({ status: 503 })
  h.overrides.set("v1/auth/csrf?logout=true", () => error(503, "service_unavailable"))
  await expect(server.repository.signOut()).rejects.toMatchObject({ status: 503 })
  expect(server.logoutNeedsRetry()).toBe(true)
  h.overrides.set("v1/auth/csrf?logout=true", () => Response.json({ csrfToken: replacement ? "csrf-b" : "csrf-a" }))
  await h.server().repository.signOut()
  expect(h.calls.filter(call => call.path === "v1/auth/logout").map(call => call.headers.get("x-csrf-token")))
    .toEqual(replacement ? [] : ["csrf-a"])
})


it.each([false, true])("startup outage logout clears only the identified account's pending analysis (retry=%s)", async retry => {
  const h = harness()
  const server = h.server()
  const owner = "42000000-0000-4000-8000-000000000001"
  const accountKey = "fitcheck.pending-analysis." + owner
  const guestKey = "fitcheck.pending-analysis.guest"
  localStorage.setItem(accountKey, "account receipt")
  localStorage.setItem(guestKey, "guest receipt")
  sessionStorage.setItem("fitcheck.demo-result", JSON.stringify({ jobId: "demo" }))
  const digest = createHash("sha256").update("csrf-a").digest("hex")
  h.overrides.set("v1/auth/session", () => error(503, "service_unavailable", [
    { code: "logout_session_digest", location: [digest, owner] },
  ]))
  h.overrides.set("v1/auth/csrf?logout=true", () => Response.json({ csrfToken: "csrf-a" }))
  await expect(server.repository.loadSnapshot()).rejects.toMatchObject({ status: 503 })
  if (retry) {
    h.overrides.set("v1/auth/logout", () => error(503, "service_unavailable"))
    await expect(server.repository.signOut()).rejects.toMatchObject({ status: 503 })
    expect(localStorage.getItem(accountKey)).toBe("account receipt")
    h.overrides.delete("v1/auth/logout")
  }
  await (retry ? h.server() : server).repository.signOut()
  expect(localStorage.getItem(accountKey)).toBeNull()
  expect(localStorage.getItem(guestKey)).toBe("guest receipt")
  expect(sessionStorage.getItem("fitcheck.demo-result")).toBe(JSON.stringify({ jobId: "demo" }))
})

it.each(["account", "demo"] as const)("extracts pasted text with identity/CSRF without analysis admission (%s)", async flow => {
  const h = harness(), server = h.server()
  await server.repository.loadSnapshot()
  if (flow === "demo") {
    await server.repository.signOut()
    await server.createGuest()
  }
  const text = "Нужен разработчик React и TypeScript для создания интерфейса."
  h.overrides.set("v1/extractions", () => {
    if (flow === "demo" && !h.calls.at(-1)?.guest) return error(401, "unauthenticated")
    return Response.json({ vacancy: { ...detectedJob, url: undefined, description: text } })
  })
  const draft = await server.api.extractVacancyText(text)
  expect(draft).toMatchObject({ sourceMode: "text", rawSource: text, description: text })
  const extraction = h.calls.at(-1)!
  expect(extraction.guest).toBe(flow === "demo")
  expect(extraction.body).toEqual({ type: "text", text })
  expect(extraction.headers.get("x-csrf-token")).toBe(flow === "account" ? "csrf-a" : "guest-proof")
  expect(h.calls.some(call => call.path === "v1/analysis-jobs")).toBe(false)
})

it("round-trips the original source independently of corrected account requirements", async () => {
  const h = harness(), server = h.server()
  await server.repository.loadSnapshot()
  const { textDraft } = await import("@/test-fixtures/text-draft")
  const draft = { ...await textDraft("Original task requirements to preserve."), description: "Corrected task requirements." }
  await server.repository.saveDraft("a", draft)
  const body = h.calls.at(-1)!.body
  expect(body).toMatchObject({ rawSource: draft.rawSource, vacancy: { description: draft.description } })
  h.overrides.set("v1/draft", () => Response.json(body))
  expect((await server.repository.loadSnapshot()).draft).toMatchObject({ rawSource: draft.rawSource, description: draft.description })
})
