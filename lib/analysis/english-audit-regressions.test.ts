import { expect, it, vi } from "vitest"
import cases from "@/test-fixtures/english-audit-regressions.json"
import { defaultProfile, detectedJob, goAnalysis } from "@/lib/mock-data"
import type { AnalysisRequest } from "@/lib/types"
import { englishAuditAllowsStrength, englishAuditAllowsReport, englishAuditSchema } from "./english-audit"
import { analyzeJob, type AnalysisTransport } from "./service"
import { englishEvaluationCases } from "./__eval__/english-audit"

function requestFor(item: {profile: string | null; job: object; profileData?: AnalysisRequest["profile"]}): AnalysisRequest {
  return {profile: {...defaultProfile, ...item.profileData, englishLevel: item.profile as AnalysisRequest["profile"]["englishLevel"]}, job: {...detectedJob, ...item.job}, locale: "en", memory: []}
}

it.each(cases)("contract without NLP reclassification: $id", item => {
  expect(englishAuditAllowsStrength(requestFor(item), item.contractAudit)).toBe(item.contractExpected.strengthAllowed)
})

it.each(cases)("numeric invariant without an English strength: $id", item => {
  const proof = englishAuditSchema.parse(item.contractAudit)
  const required = proof.englishRequirements.filter(item => item.required)
  const levels = (required.length ? required : proof.englishRequirements).map(item => item.level)
  const report = {...goAnalysis, summary: "English comparison: " + levels.join(" "), score: 100, breakdown: {...goAnalysis.breakdown, english: 100}, strengthEvidence: []}
  expect(englishAuditAllowsReport(requestFor(item), report, proof)).toBe(item.contractExpected.perfectReportWithoutStrengthAllowed)
})

it.each(englishEvaluationCases)("prepared gold audit publication: $id", async item => {
  const request = requestFor(item)
  const proof = englishAuditSchema.parse({englishRequirementsComplete: item.evaluation.complete, englishRequirements: item.evaluation.englishRequirements})
  const ranks = {A1: 1, A2: 2, B1: 3, B2: 4, C1: 5, C2: 6}
  const profiles = {Basic: 2, Intermediate: 3, "Upper Intermediate": 4, Advanced: 5, Fluent: 6}
  const required = proof.englishRequirements.filter(item => item.required)
  const selectedLevels = required.length ? required : proof.englishRequirements
  const minimum = selectedLevels.length ? Math.max(...selectedLevels.map(item => ranks[item.level])) : undefined
  const matches = minimum != null && request.profile.englishLevel != null && profiles[request.profile.englishLevel] >= minimum
  const raw = {...goAnalysis, strengths: matches ? ["english"] : [], summary: minimum == null ? "No English CEFR requirement." : `English ${matches ? "meets" : "is below"} ${selectedLevels.map(item => item.level).join(" ")}.`, breakdown: {...goAnalysis.breakdown, english: matches || minimum == null ? goAnalysis.breakdown.english : 35}}
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => raw), {
    structuredEnglishAudit: true as const,
    verifyGrounding: vi.fn(async () => ({supported: true, unsupportedClaims: [], ...(request.profile.experienceYears == null || request.profile.englishLevel == null || !request.profile.workFormats.length ? {unverifiedRequirements: []} : {}), ...proof})),
  })
  if (!item.evaluation.complete) {
    await expect(analyzeJob(request, transport)).rejects.toMatchObject({code: "invalid_output"})
    expect(transport).toHaveBeenCalledTimes(1)
    expect(transport.verifyGrounding).toHaveBeenCalledTimes(2)
    return
  }
  const result = await analyzeJob(request, transport)
  expect(transport).toHaveBeenCalledTimes(1)
  expect(transport.verifyGrounding).toHaveBeenCalledTimes(1)
  expect(result.score).toBe(raw.score)
  expect(result.breakdown.english).toBe(raw.breakdown.english)
  expect(result.strengthEvidence?.some(fact => fact.id === "english") ?? false).toBe(matches)
})
