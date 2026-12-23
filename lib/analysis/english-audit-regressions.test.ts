import { expect, it, vi } from "vitest"
import cases from "@/test-fixtures/english-audit-regressions.json"
import { defaultProfile, detectedJob, goAnalysis } from "@/lib/mock-data"
import type { AnalysisRequest } from "@/lib/types"
import { englishAuditAllowsStrength, englishAuditAllowsReport, englishAuditSchema } from "./english-audit"
import { analyzeJob, type AnalysisTransport } from "./service"

function requestFor(item: typeof cases[number]): AnalysisRequest {
  return {profile: {...defaultProfile, englishLevel: item.profile as AnalysisRequest["profile"]["englishLevel"]}, job: {...detectedJob, ...item.job}, locale: "en", memory: []}
}

it.each(cases)("shared English audit regression: $id", item => {
  expect(englishAuditAllowsStrength(requestFor(item), item.audit)).toBe(item.accepted)
})

it.each(cases.filter(item => item.accepted))("publishes without retry or score changes: $id", async item => {
  const raw = {...goAnalysis, strengths: ["english"]}
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => raw), {
    structuredEnglishAudit: true as const,
    verifyGrounding: vi.fn(async () => ({supported: true, unsupportedClaims: [], ...englishAuditSchema.parse(item.audit)})),
  })
  const result = await analyzeJob(requestFor(item), transport)
  expect(transport).toHaveBeenCalledTimes(1)
  expect(transport.verifyGrounding).toHaveBeenCalledTimes(1)
  expect(result.score).toBe(raw.score)
  expect(result.breakdown.english).toBe(raw.breakdown.english)
  expect(result.strengthEvidence?.[0].id).toBe("english")
})

it.each(cases.filter(item => !item.accepted))("rejects a perfect report even without the English strength: $id", item => {
  const report = {...goAnalysis, score: 100, breakdown: {...goAnalysis.breakdown, english: 100}, strengthEvidence: []}
  expect(englishAuditAllowsReport(requestFor(item), report, item.audit)).toBe(false)
})
