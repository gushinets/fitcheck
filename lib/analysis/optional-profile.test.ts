import { expect, it, vi } from "vitest"
import { defaultProfile, detectedJob, goAnalysis } from "@/lib/mock-data"
import type { AnalysisRequest } from "@/lib/types"
import { analyzeJob, type AnalysisTransport } from "./service"
import { buildStrengthEvidence } from "./grounding"

const request: AnalysisRequest = {
  profile: {...defaultProfile, experienceYears: null, englishLevel: null, workFormats: []},
  job: {...detectedJob, experienceLevel: undefined, description: "English B2 required for client calls."},
  locale: "en", memory: [],
}
const requirement = {field: "englishLevel" as const, requirement: "English B2 for client calls", taskQuote: request.job.description, important: true}

it.each([null, "Basic", "Advanced"] as const)("grounds B2 English strengths against the actual profile level (%s)", englishLevel => {
  const facts = buildStrengthEvidence({...request, profile: {...request.profile, englishLevel}})
  expect(facts.some(fact => fact.id === "english")).toBe(englishLevel === "Advanced")
})

it("retains score, concrete unverified requirements and a conditional GO", async () => {
  const transport: AnalysisTransport = vi.fn(async () => ({...goAnalysis, strengths: [], risks: ["English B2 is unverified"], unverifiedRequirements: [requirement], fitCondition: "Suitable if you confirm English B2"}))
  const result = await analyzeJob(request, transport)
  expect(result.score).toBe(goAnalysis.score)
  expect(result.strengths).toEqual([])
  expect(result.unverifiedRequirements).toEqual([requirement])
  expect(result.fitCondition).toContain("B2")
})

it.each([
  {unverifiedRequirements: [requirement], fitCondition: null},
  {unverifiedRequirements: [{...requirement, taskQuote: "English C2 required"}], fitCondition: "Suitable if you confirm English"},
  {unverifiedRequirements: [requirement], fitCondition: "Suitable if you confirm English", risks: []},
])("rejects unsafe model output before publication: %s", async changes => {
  const transport: AnalysisTransport = vi.fn(async () => ({...goAnalysis, strengths: [], ...changes}))
  await expect(analyzeJob(request, transport)).rejects.toMatchObject({code: "invalid_output"})
  expect(transport).toHaveBeenCalledTimes(2)
})

it("returns no unknown-field warnings when the task has no such requirements", async () => {
  const result = await analyzeJob({...request, job: {...detectedJob, description: "Build a Python API.", experienceLevel: undefined}}, async () => ({...goAnalysis, strengths: [], risks: [], unverifiedRequirements: [], fitCondition: null}))
  expect(result.score).toBe(goAnalysis.score)
  expect(result.risks).toEqual([])
  expect(result.unverifiedRequirements).toEqual([])
  expect(result.fitCondition).toBeNull()
})

it.each([
  "English B2 and German C1 are required.",
  "German C1 and English B2 are required.",
  "English B2 is required. German C1 is a plus.",
  "B2 English and C1 German required.",
  "Английский B2, немецкий C1.",
])("associates CEFR with English in a multilingual task: %s", description => {
  const value = {...request, profile: {...request.profile, englishLevel: "Upper Intermediate" as const}, job: {...request.job, description}}
  expect(buildStrengthEvidence(value).some(fact => fact.id === "english")).toBe(true)
})

it.each(["English level: B2", "Английский на уровне B2", "B2+ English", "English at B2 level", "English must be at least B2", "Английский язык не ниже B2", "English is required. The role also mentions level B2."])("does not offer Basic English as a strength for %s", description => {
  expect(buildStrengthEvidence({...request, profile: {...request.profile, englishLevel: "Basic"}, job: {...request.job, description}}).some(fact => fact.id === "english")).toBe(false)
})
it("uses required B2 instead of preferred C1 for an English strength", () => {
  expect(buildStrengthEvidence({...request, profile: {...request.profile, englishLevel: "Upper Intermediate"}, job: {...request.job, description: "English B2 required, English C1 preferred"}}).some(fact => fact.id === "english")).toBe(true)
})
it("validates an unverified English requirement quoted only from task skills", async () => {
  const task = {...request.job, title: "Build a dashboard", description: "Build a React app", skills: ["English B2"]}
  const result = await analyzeJob({...request, job: task}, async () => ({...goAnalysis, strengths: [], risks: ["Verify English B2"], fitCondition: "Suitable if you confirm English B2", unverifiedRequirements: [{...requirement, taskQuote: "English B2"}]}))
  expect(result.unverifiedRequirements?.[0].taskQuote).toBe("English B2")
})

it.each([[null, false], ["Basic", false], ["Advanced", true]] as const)("grounds English from a skill tag at profile level %s", (englishLevel, eligible) => {
  const job = {...request.job, title: "Build a dashboard", description: "Build an app", skills: ["English level: B2"]}
  const fact = buildStrengthEvidence({...request, job, profile: {...request.profile, englishLevel}}).find(item => item.id === "english")
  expect(Boolean(fact)).toBe(eligible)
  if (fact) expect(fact.taskFields).toEqual(["skills.0"])
})

it("does not downgrade required English C1 because German B2 is preferred", () => {
  const description = "Обязателен английский C1 (немецкий B2 желателен). Для чтения требуется английский B2."
  const facts = buildStrengthEvidence({...request, profile: {...request.profile, englishLevel: "Upper Intermediate"}, job: {...request.job, description}})
  expect(facts.some(fact => fact.id === "english")).toBe(false)
})

it("rejects duplicate unverified requirements before publication", async () => {
  const transport: AnalysisTransport = vi.fn(async () => ({...goAnalysis, strengths: [], risks: ["Verify English"], unverifiedRequirements: [requirement, {...requirement}], fitCondition: "Suitable if you confirm English B2"}))
  await expect(analyzeJob(request, transport)).rejects.toMatchObject({code: "invalid_output"})
})
