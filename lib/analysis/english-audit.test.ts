import { expect, it, vi } from "vitest"
import { defaultProfile, detectedJob, goAnalysis } from "@/lib/mock-data"
import type { AnalysisRequest, EnglishLevel } from "@/lib/types"
import { englishAuditAllowsStrength, englishAuditAllowsReport, englishAuditConflict, englishAuditSchema, type EnglishAudit } from "./english-audit"
import { analyzeJob, type AnalysisTransport } from "./service"
import { fitAnalysisSchema } from "./schema"
import { groundingAuditSchemaFor } from "./audit-schema"
import { validateRequirementCoverage } from "./normalize"

function request(englishLevel: EnglishLevel | null = "Advanced"): AnalysisRequest {
  return {profile: {...defaultProfile, englishLevel}, job: {...detectedJob, title: "Customer support", description: "English B2 required", skills: []}, locale: "en", memory: []}
}
function proof(value: AnalysisRequest, level: "A1" | "A2" | "B1" | "B2" | "C1" | "C2" = "B2"): EnglishAudit {
  return {englishRequirementsComplete: true, englishRequirements: [{level, required: true, taskQuote: value.job.description, taskSource: "description", languageContext: {source: "description", quote: value.job.description}}]}
}
function transport(raw: object, outputs: unknown[]): AnalysisTransport {
  let position = 0
  return Object.assign(vi.fn(async () => raw), {structuredEnglishAudit: true as const,
    verifyGrounding: vi.fn(async () => ({supported: true, unsupportedClaims: [], ...outputs[Math.min(position++, outputs.length - 1)] as object}))}) as AnalysisTransport
}

it.each(([['Basic', 2], ['Intermediate', 3], ['Upper Intermediate', 4], ['Advanced', 5], ['Fluent', 6]] as const).flatMap(([profile, rank]) => ([['A1', 1], ['A2', 2], ['B1', 3], ['B2', 4], ['C1', 5], ['C2', 6]] as const).map(([level, minimum]) => ({profile, rank, level, minimum}))))("compares verified CEFR $level against $profile", ({profile, rank, level, minimum}) => {
  const value = request(profile)
  value.job.description = `English ${level}`
  expect(englishAuditAllowsStrength(value, proof(value, level))).toBe(rank >= minimum)
})

it.each([true, false])("checks numeric contradictions independently of the English strength (%s)", selected => {
  for (const [profile, english] of [["Basic", 100], ["Advanced", 0]] as const) {
    const value = request(profile)
    const report = {...goAnalysis, breakdown: {...goAnalysis.breakdown, english}, strengthEvidence: selected ? [{id: "english", profileFields: ["englishLevel"], taskFields: ["description"]}] : []}
    expect(englishAuditAllowsReport(value, report, proof(value))).toBe(false)
  }
})

it("does not turn unknown English into either a confirmed match or automatic mismatch", () => {
  const value = request(null)
  expect(englishAuditAllowsStrength(value, proof(value))).toBe(false)
  const item = {field: "englishLevel" as const, requirement: "English B2", taskQuote: value.job.description, important: false}
  expect(englishAuditAllowsReport(value, {...goAnalysis, score: 100, breakdown: {...goAnalysis.breakdown, english: 100}, strengthEvidence: [], unverifiedRequirements: [item]}, {...proof(value), unverifiedRequirements: [{...item, reportIndex: 0, englishRequirementIndex: 0}]})).toBe(true)
})

it.each([0, 100])("does not turn an empty extraction into a threshold or score change (%s)", english => {
  const value = request()
  const empty = {englishRequirementsComplete: true, englishRequirements: []}
  expect(englishAuditAllowsStrength(value, empty)).toBe(false)
  expect(englishAuditAllowsReport(value, {...goAnalysis, breakdown: {...goAnalysis.breakdown, english}, strengthEvidence: []}, empty)).toBe(true)
})

it.each([
  {taskSource: "title"}, {taskSource: "skills.99"}, {taskSource: null}, {languageContext: null},
  {languageContext: {source: "title", quote: "Invented"}}, {level: "C1"}, {level: "B2B"}, {required: "true"}, {taskQuote: "Invented English B2"},
])("rejects malformed or ungrounded evidence: %j", change => {
  const value = request()
  const base = proof(value)
  expect(englishAuditConflict(value, {...base, englishRequirements: [{...base.englishRequirements[0], ...change}]})).toBeTruthy()
})

it.each(["skills.01", "skills.-1", "skills", "profile.englishLevel", "__proto__"])("does not coerce source path %s", taskSource => {
  const value = request()
  expect(englishAuditSchema.safeParse({...proof(value), englishRequirements: [{...proof(value).englishRequirements[0], taskSource}]}).success).toBe(false)
})

it("requires explicit source and context even for inline evidence", () => {
  expect(englishAuditSchema.safeParse({englishRequirementsComplete: true, englishRequirements: [{level: "B2", required: true, taskQuote: "English B2"}]}).success).toBe(false)
  expect(englishAuditSchema.safeParse({supported: true} as unknown).success).toBe(false)
})

it("rejects duplicate evidence", () => {
  const value = request()
  const base = proof(value)
  expect(englishAuditConflict(value, {...base, englishRequirements: [base.englishRequirements[0], base.englishRequirements[0]]})).toContain("duplicate")
})

it("keeps B2B fragments separate from complete source tokens", () => {
  const value = request()
  value.job = {...value.job, title: "English B2B copywriter", skills: ["English B2"]}
  const item = {level: "B2" as const, required: true, taskQuote: "English B2", taskSource: "title", languageContext: {source: "skills.0", quote: "English B2"}}
  expect(englishAuditConflict(value, {englishRequirementsComplete: true, englishRequirements: [item]})).toBeTruthy()
  expect(englishAuditConflict(value, {englishRequirementsComplete: true, englishRequirements: [{...item, taskSource: "skills.0"}]})).toBeUndefined()
})

it("corrects only the audit after a false quote, keeping the report and two-stage protocol", async () => {
  const value = request()
  const good = proof(value)
  const bad = {...good, englishRequirements: [{...good.englishRequirements[0], taskQuote: "Invented B2"}]}
  const engine = transport({...goAnalysis, strengths: ["english"]}, [bad, good])
  const result = await analyzeJob(value, engine)
  expect(result.score).toBe(goAnalysis.score)
  expect(result.strengthEvidence?.[0].taskFields).toEqual(["description"])
  expect(engine).toHaveBeenCalledTimes(1)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(2)
})

it("does not accept supported=true without complete structured evidence", async () => {
  const engine = transport({...goAnalysis, strengths: []}, [{}])
  await expect(analyzeJob(request(), engine)).rejects.toMatchObject({code: "invalid_output"})
  expect(engine).toHaveBeenCalledTimes(1)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(2)
})

it("leaves semantic rejection to the independent auditor", async () => {
  const value = request()
  let generation = 0, audit = 0
  const engine: AnalysisTransport = Object.assign(vi.fn(async () => ({...goAnalysis, strengths: ["english"], summary: generation++ ? "English matches B2." : "German C1 is a verified strength."})), {
    structuredEnglishAudit: true as const,
    verifyGrounding: vi.fn(async () => ({...proof(value), supported: audit++ > 0, unsupportedClaims: audit === 1 ? ["German C1 is not in this profile."] : []})),
  })
  expect((await analyzeJob(value, engine)).summary).toBe("English matches B2.")
  expect(engine).toHaveBeenCalledTimes(2)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(2)
})

it.each(["timeout", "upstream"] as const)("does not mask auditor %s as a semantic conflict", async code => {
  const {AnalysisServiceError} = await import("./service")
  const engine = transport({...goAnalysis, strengths: []}, [])
  vi.mocked(engine.verifyGrounding!).mockRejectedValue(new AnalysisServiceError(code, "provider failure"))
  await expect(analyzeJob(request(), engine)).rejects.toMatchObject({code})
  expect(engine).toHaveBeenCalledTimes(1)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(1)
})

it.each(["en", "ru"] as const)("keeps all optional fields unknown and the score unchanged (%s)", async locale => {
  const value = {...request(null), locale, job: {...request(null).job, experienceLevel: "No experience requirement"}, profile: {...request(null).profile, experienceYears: null, workFormats: []}}
  const item = {field: "englishLevel" as const, requirement: "English B2", taskQuote: value.job.description, important: true}
  const raw = {...goAnalysis, strengths: [], risks: ["Verify B2"], unverifiedRequirements: [item], fitCondition: locale === "ru" ? "Подходит, если вы подтвердите B2" : "Suitable if you confirm B2"}
  const engine: AnalysisTransport = Object.assign(vi.fn(async () => raw), {structuredEnglishAudit: true as const,
    verifyGrounding: vi.fn(async () => ({...proof(value), supported: true, unsupportedClaims: [], fitConditionSupported: true, unverifiedRequirements: [{...item, reportIndex: 0, englishRequirementIndex: 0}]}))})
  const result = await analyzeJob(value, engine)
  expect(result.score).toBe(raw.score)
  expect(result.strengthEvidence).toEqual([])
  expect(result.unverifiedRequirements).toEqual([item])
  expect(result.fitCondition).toBe(raw.fitCondition)
  expect(engine).toHaveBeenCalledTimes(1)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(1)
})

it.each([null, 1, 0] as const)("verifies reportIndex bijection and importance: %s", reportIndex => {
  const value = request(null)
  const item = {field: "englishLevel" as const, requirement: "English B2", taskQuote: value.job.description, important: true}
  const report = {...goAnalysis, strengths: [], risks: ["Verify B2"], unverifiedRequirements: [item], fitCondition: "Suitable if you confirm B2"}
  const audited = [{...item, important: reportIndex !== 0, reportIndex}]
  expect(() => validateRequirementCoverage(report, audited, value)).toThrow()
})


it("preserves generation correction for legacy transports without structured audit", async () => {
  const {AnalysisServiceError} = await import("./service")
  const engine: AnalysisTransport = Object.assign(vi.fn(async () => ({...goAnalysis, strengths: []})), {
    verifyGrounding: vi.fn().mockRejectedValueOnce(new AnalysisServiceError("invalid_output", "legacy invalid audit")).mockResolvedValue(true),
  })
  expect((await analyzeJob(request(), engine)).score).toBe(goAnalysis.score)
  expect(engine).toHaveBeenCalledTimes(2)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(2)
})

it.each([
  {title: "Build dashboard", description: "English B2 required", skills: ["Python"], source: "description", context: "description", expected: ["description"]},
  {title: "English customer support", description: "CEFR B2 required", skills: ["Python"], source: "description", context: "title", expected: ["description", "title"]},
  {title: "Build dashboard", description: "English B2 required", skills: ["Python", "English B2"], source: "skills.1", context: "description", expected: ["skills.1", "description"]},
])("publishes only independently confirmed English sources: $expected", async item => {
  const value = request()
  value.job = {...value.job, title: item.title, description: item.description, skills: item.skills}
  const quote = item.source === "description" ? item.description : item.skills[1]
  const context = item.context === "title" ? item.title : item.description
  const audit = {...proof(value), englishRequirements: [{level: "B2" as const, required: true, taskQuote: quote, taskSource: item.source, languageContext: {source: item.context, quote: context}}]}
  const engine = transport({...goAnalysis, strengths: ["english"]}, [audit])
  const result = await analyzeJob(value, engine)
  expect(result.strengthEvidence?.[0].taskFields).toEqual(item.expected)
  expect(result.score).toBe(goAnalysis.score)
  expect(engine).toHaveBeenCalledTimes(1)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(1)
})


it("preserves other strength provenance when publishing the audited English sources", async () => {
  const value = request()
  value.job.skills = [value.profile.skills[0]]
  const engine = transport({...goAnalysis, strengths: ["english", "skill:0"]}, [proof(value)])
  const result = await analyzeJob(value, engine)
  expect(result.strengthEvidence?.map(fact => [fact.id, fact.taskFields])).toEqual([["english", ["description"]], ["skill:0", ["skills"]]])
})

it.each([
  {profile: "Upper Intermediate" as const, expected: ["description"]},
  {profile: "Advanced" as const, expected: ["description", "skills.1"]},
])("excludes unmet preferences from confirmed English provenance: $profile", async ({profile, expected}) => {
  const value = request(profile)
  value.job.skills = ["Python", "English C1 preferred"]
  const audit = {...proof(value), englishRequirements: [...proof(value).englishRequirements, {level: "C1" as const, required: false, taskQuote: "English C1 preferred", taskSource: "skills.1", languageContext: {source: "skills.1", quote: "English C1 preferred"}}]}
  const engine = transport({...goAnalysis, strengths: ["english"]}, [audit])
  expect((await analyzeJob(value, engine)).strengthEvidence?.[0].taskFields).toEqual(expected)
  expect(engine).toHaveBeenCalledTimes(1)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(1)
})

function unknownEnglishPair(quotes = ["English B2 for calls", "English C1 for presentations"], levels: ("B2" | "C1")[] = ["B2", "C1"]) {
  const value = request(null)
  value.job.description = quotes.join(". ")
  const items = quotes.map(taskQuote => ({field: "englishLevel" as const, requirement: taskQuote, taskQuote, important: true}))
  const audit = {supported: true, unsupportedClaims: [], fitConditionSupported: true, englishRequirementsComplete: true,
    englishRequirements: quotes.map((taskQuote, index) => ({level: levels[index], required: true, taskQuote, taskSource: "description", languageContext: {source: "description", quote: taskQuote}})),
    unverifiedRequirements: items.map((item, index) => ({...item, reportIndex: index, englishRequirementIndex: index}))}
  const raw = {...goAnalysis, strengths: [], risks: ["Verify B2 and C1"], unverifiedRequirements: items, fitCondition: "Suitable if you confirm B2 for calls and C1 for presentations"}
  return {value, raw, audit}
}

it("does not let one unverified item cover the full English inventory", () => {
  const {value, audit} = unknownEnglishPair()
  audit.unverifiedRequirements.pop()
  expect(englishAuditConflict(value, audit)).toBeTruthy()
})


it.each(["missing", "null", "duplicate", "range", "field", "cefr", "bool", "negative"])("rejects incorrect English extraction links: %s", bad => {
  const {value, audit} = unknownEnglishPair()
  const changed: Record<string, unknown> = audit.unverifiedRequirements[1]
  if (bad === "missing") delete changed.englishRequirementIndex
  else if (bad === "null") changed.englishRequirementIndex = null
  else if (bad === "duplicate") changed.englishRequirementIndex = 0
  else if (bad === "range") changed.englishRequirementIndex = 2
  else if (bad === "field") changed.field = "experienceYears"
  else if (bad === "cefr") changed.taskQuote = audit.unverifiedRequirements[0].taskQuote
  else if (bad === "bool") changed.englishRequirementIndex = true
  else changed.englishRequirementIndex = -1
  expect(englishAuditConflict(value, audit)).toBeTruthy()
})

it("publishes both requirements in audited order without exposing extraction links", async () => {
  const {value, raw, audit} = unknownEnglishPair()
  audit.unverifiedRequirements.reverse()
  const engine = transport(raw, [audit])
  const result = await analyzeJob(value, engine)
  expect(result.unverifiedRequirements?.map(item => item.requirement)).toEqual(["English C1 for presentations", "English B2 for calls"])
  expect(JSON.stringify(result)).not.toContain("englishRequirementIndex")
  expect(result.score).toBe(raw.score)
  expect(engine).toHaveBeenCalledTimes(1)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(1)
})

it("fails a repeated partial English audit without publishing the partial GO", async () => {
  const {value, raw, audit} = unknownEnglishPair()
  raw.unverifiedRequirements.pop()
  raw.fitCondition = "Suitable if you confirm B2 for calls"
  audit.unverifiedRequirements.pop()
  const engine = transport(raw, [audit, audit])
  await expect(analyzeJob(value, engine)).rejects.toMatchObject({code: "invalid_output"})
  expect(engine).toHaveBeenCalledTimes(1)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(2)
})

it("keeps generation correction when a complete auditor finds the omitted report item", async () => {
  const {value, raw, audit} = unknownEnglishPair()
  const omitted = {...raw, unverifiedRequirements: raw.unverifiedRequirements.slice(0, 1), fitCondition: "Suitable if you confirm B2"}
  const discovered = {...audit, unverifiedRequirements: audit.unverifiedRequirements.map((item, index) => ({...item, reportIndex: index ? null : 0}))}
  let generation = 0, check = 0
  const engine: AnalysisTransport = Object.assign(vi.fn(async () => generation++ ? raw : omitted), {structuredEnglishAudit: true as const,
    verifyGrounding: vi.fn(async () => check++ ? audit : discovered)})
  const result = await analyzeJob(value, engine)
  expect(result.unverifiedRequirements).toHaveLength(2)
  expect(result.fitCondition).toContain("C1")
  expect(engine).toHaveBeenCalledTimes(2)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(2)
})

it("corrects the partial English audit without regenerating an already complete report", async () => {
  const {value, raw, audit} = unknownEnglishPair()
  const partial = {...audit, unverifiedRequirements: audit.unverifiedRequirements.slice(0, 1)}
  const engine = transport(raw, [partial, audit])
  expect((await analyzeJob(value, engine)).unverifiedRequirements).toHaveLength(2)
  expect(engine).toHaveBeenCalledTimes(1)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(2)
})

it("retains non-CEFR English unknown requirements without an extraction index", async () => {
  const value = request(null)
  value.job.description = "English customer calls required"
  const item = {field: "englishLevel" as const, requirement: "English customer calls", taskQuote: value.job.description, important: true}
  const raw = {...goAnalysis, strengths: [], risks: ["Verify English for calls"], unverifiedRequirements: [item], fitCondition: "Suitable if you confirm English for customer calls"}
  const audit = {englishRequirementsComplete: true, englishRequirements: [], unverifiedRequirements: [{...item, reportIndex: 0}], fitConditionSupported: true}
  const engine = transport(raw, [audit])
  const result = await analyzeJob(value, engine)
  expect(result.unverifiedRequirements).toEqual([item])
  expect(result.score).toBe(raw.score)
  expect(engine).toHaveBeenCalledTimes(1)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(1)
})


it("does not replace a reading requirement with a second calls citation of the same grade", async () => {
  const {value, raw, audit} = unknownEnglishPair(["English B2 for calls", "English B2 for reading manuals"], ["B2", "B2"])
  raw.risks = ["Verify English B2"]
  raw.fitCondition = "Suitable if you confirm English B2 for calls and reading manuals"
  audit.unverifiedRequirements[1] = {...audit.unverifiedRequirements[1], requirement: "B2 for client calls", taskQuote: "English B2 for calls"}
  const engine = transport(raw, [audit, audit])
  await expect(analyzeJob(value, engine)).rejects.toMatchObject({code: "invalid_output"})
  expect(engine).toHaveBeenCalledTimes(1)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(2)
})

it.each([11, 20])("publishes every supported English requirement (%s items)", async count => {
  const quotes = Array.from({length: count}, (_, index) => `English B2 for task ${String(index).padStart(2, "0")}`)
  const {value, raw, audit} = unknownEnglishPair(quotes, quotes.map(() => "B2"))
  raw.risks = ["Verify English B2"]
  raw.fitCondition = "Suitable if you confirm English B2 for all listed activities"
  const engine = transport(raw, [audit])
  const result = await analyzeJob(value, engine)
  expect(result.unverifiedRequirements?.map(item => item.taskQuote)).toEqual(quotes)
  expect(result.score).toBe(raw.score)
  expect(engine).toHaveBeenCalledTimes(1)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(1)
})

it.each(["short", "broad", "repeat", "narrow_extraction", "unicode"])("keeps source identity across different citation boundaries: %s", async variant => {
  const {value, raw, audit} = unknownEnglishPair(["English B2 for calls", "English B2 for reading manuals"], ["B2", "B2"])
  raw.risks = ["Verify English B2"]
  raw.fitCondition = "Suitable if you confirm English B2 for calls and reading manuals"
  if (variant === "short") for (const item of audit.unverifiedRequirements) item.taskQuote = item.taskQuote.slice("English ".length)
  else if (variant === "broad") audit.unverifiedRequirements[1].taskQuote = value.job.description
  else if (variant === "repeat") value.job.description += ". English B2 for calls."
  else if (variant === "narrow_extraction") audit.englishRequirements[1].taskQuote = "B2 for reading"
  else value.job.description = "📞 " + value.job.description
  const engine = transport(raw, [audit])
  const result = await analyzeJob(value, engine)
  expect(result.unverifiedRequirements).toHaveLength(2)
  expect(result.unverifiedRequirements?.[1].requirement).toContain("reading")
  expect(engine).toHaveBeenCalledTimes(1)
  expect(engine.verifyGrounding).toHaveBeenCalledTimes(1)
})

it.each(["ambiguous", "other_source"])("rejects unmatched original CEFR anchors: %s", variant => {
  const {value, audit} = unknownEnglishPair(["English B2 for calls", "English B2 for reading manuals"], ["B2", "B2"])
  if (variant === "ambiguous") audit.englishRequirements[1].taskQuote = value.job.description
  else {
    value.job.skills = ["English B2 for reading manuals"]
    audit.englishRequirements[1].taskSource = "skills.0"
    audit.unverifiedRequirements[1].taskQuote = "English B2 for calls"
  }
  expect(englishAuditConflict(value, audit)).toBeTruthy()
})

it("rejects twenty-one report or audit requirements", () => {
  const quotes = Array.from({length: 21}, (_, index) => `English B2 for task ${String(index).padStart(2, "0")}`)
  const {value, raw, audit} = unknownEnglishPair(quotes, quotes.map(() => "B2"))
  expect(fitAnalysisSchema.safeParse(raw).success).toBe(false)
  expect(groundingAuditSchemaFor(value).safeParse(audit).success).toBe(false)
})
