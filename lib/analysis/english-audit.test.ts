import { expect, it, vi } from "vitest"
import { defaultProfile, detectedJob, goAnalysis } from "@/lib/mock-data"
import { analyzeJob, type AnalysisTransport } from "./service"
import { englishAuditAllowsStrength } from "./english-audit"
import type { AnalysisRequest } from "@/lib/types"

const cases = [
  {description: "Английский B2 обязателен и C1 для немецкого.", levels: ["B2"] as const},
  {description: "English A2 reading and B2 speaking", levels: ["A2", "B2"] as const},
  {description: "Английский A2 для чтения и B2 устно", levels: ["A2", "B2"] as const},
]
for (const englishLevel of ["Basic", "Upper Intermediate", "Advanced"] as const) {
  it.each(cases)(`uses structured audit admission for ${englishLevel}: $description`, async ({description, levels}) => {
    const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel}, job: {...detectedJob, description}, locale: "en", memory: []}
    const proof = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: levels.map(level => ({level, required: true, taskQuote: description}))}
    let generation = 0
    const transport: AnalysisTransport = Object.assign(vi.fn(async () => ({...goAnalysis, strengths: generation++ === 0 ? ["english"] : []})), {
      structuredEnglishAudit: true as const,
      verifyGrounding: vi.fn(async () => proof),
    })
    const result = await analyzeJob(request, transport)
    expect(result.strengthEvidence?.some(fact => fact.id === "english")).toBe(englishLevel !== "Basic")
    expect(transport).toHaveBeenCalledTimes(englishLevel === "Basic" ? 2 : 1)
    expect(result).not.toHaveProperty("englishRequirements")
  })
}

it.each([true, {supported: true, unsupportedClaims: []}])("does not accept an unstructured success as English proof: %s", async proof => {
  const request: AnalysisRequest = {profile: defaultProfile, job: {...detectedJob, description: "English B2 required"}, locale: "en", memory: []}
  const transport: AnalysisTransport = Object.assign(async () => ({...goAnalysis, strengths: ["english"]}), {structuredEnglishAudit: true as const, verifyGrounding: async () => proof})
  await expect(analyzeJob(request, transport)).rejects.toMatchObject({code: "invalid_output"})
})

it("validates citations, completeness, actual levels and required versus preferred roles", () => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Upper Intermediate"}, job: {...detectedJob, description: "English B2 required and C1 preferred"}, locale: "en", memory: []}
  const proof = {englishRequirementsComplete: true, englishRequirements: [
    {level: "B2", required: true, taskQuote: request.job.description},
    {level: "C1", required: false, taskQuote: request.job.description},
  ]}
  expect(englishAuditAllowsStrength(request, proof)).toBe(true)
  expect(englishAuditAllowsStrength(request, {...proof, englishRequirementsComplete: false})).toBe(false)
  expect(englishAuditAllowsStrength(request, {...proof, englishRequirements: [{...proof.englishRequirements[0], taskQuote: "Invented B2"}]})).toBe(false)
  expect(englishAuditAllowsStrength(request, {...proof, englishRequirements: [{...proof.englishRequirements[0], level: "C2"}]})).toBe(false)
  expect(englishAuditAllowsStrength(request, {...proof, englishRequirements: [{...proof.englishRequirements[1], required: true}]})).toBe(false)
})
