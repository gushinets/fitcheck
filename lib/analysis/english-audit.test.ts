import { expect, it, vi } from "vitest"
import { defaultProfile, detectedJob, goAnalysis } from "@/lib/mock-data"
import { analyzeJob, type AnalysisTransport } from "./service"
import { englishAuditAllowsStrength, englishAuditConflict } from "./english-audit"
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
    const transport: AnalysisTransport = Object.assign(vi.fn(async () => {
      const first = generation++ === 0
      return {...goAnalysis, summary: !first && englishLevel === "Basic" ? "English A2 is below the required B2." : goAnalysis.summary, strengths: first ? ["english"] : []}
    }), {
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

it.each([
  "English B2 is required for client calls",
  "Communicate in English. German C1 is required.",
  "Communicate in English; no minimum level specified.",
])("does not turn empty extraction into an English match or a score penalty: %s", async description => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Basic"}, job: {...detectedJob, description}, locale: "en", memory: []}
  const proof = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: []}
  expect(englishAuditAllowsStrength(request, proof)).toBe(false)
  expect(englishAuditAllowsStrength({...request, profile: {...request.profile, englishLevel: "Advanced"}}, proof)).toBe(false)
  let generation = 0
  let auditAttempt = 0
  const correctedProof = description.startsWith("English B2") ? {...proof, englishRequirements: [{level: "B2" as const, required: true, taskQuote: description}]} : proof
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => ({...goAnalysis, summary: description.startsWith("English B2") ? "English A2 is below the required B2." : goAnalysis.summary, risks: [], strengths: generation++ === 0 ? ["skill:0", "english"] : ["skill:0"]})), {
    structuredEnglishAudit: true as const,
    verifyGrounding: vi.fn(async () => auditAttempt++ === 0 ? proof : correctedProof),
  })
  const result = await analyzeJob(request, transport)
  expect(result.strengthEvidence?.map(fact => fact.id)).toEqual(["skill:0"])
  expect(result.score).toBe(goAnalysis.score)
  expect(result.risks).toEqual([])
  expect(transport).toHaveBeenCalledTimes(2)
})

it.each([true, false])("fails closed on a repeated empty audit (English strength: %s)", async selected => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Basic"}, job: {...detectedJob, description: "English B2 is required for client calls"}, locale: "en", memory: []}
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => ({...goAnalysis, strengths: selected ? ["english"] : []})), {
    structuredEnglishAudit: true as const,
    verifyGrounding: vi.fn(async () => ({supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: []})),
  })
  await expect(analyzeJob(request, transport)).rejects.toMatchObject({code: "invalid_output"})
  expect(transport).toHaveBeenCalledTimes(1)
  expect(transport.verifyGrounding).toHaveBeenCalledTimes(2)
})

it.each([
  {description: "German A2 required. English B2 required.", taskQuote: "German A2 required."},
  {description: "Немецкий A2 обязателен. Английский B2 обязателен.", taskQuote: "Немецкий A2 обязателен."},
])("rejects foreign-language evidence and recovers without changing the score: $description", async ({description, taskQuote}) => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Basic"}, job: {...detectedJob, description}, locale: "en", memory: []}
  const proof = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [{level: "A2" as const, required: true, taskQuote}]}
  expect(englishAuditAllowsStrength(request, proof)).toBe(false)
  let generation = 0
  let auditAttempt = 0
  const correctedProof = {...proof, englishRequirements: [{level: "B2" as const, required: true, taskQuote: description.split(". ")[1]}]}
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => ({...goAnalysis, summary: "English A2 is below the required B2.", risks: [], strengths: generation++ === 0 ? ["skill:0", "english"] : ["skill:0"]})), {
    structuredEnglishAudit: true as const,
    verifyGrounding: vi.fn(async () => auditAttempt++ === 0 ? proof : correctedProof),
  })
  const result = await analyzeJob(request, transport)
  expect(result.strengthEvidence?.map(fact => fact.id)).toEqual(["skill:0"])
  expect(result.score).toBe(goAnalysis.score)
  expect(result.risks).toEqual([])
  expect(transport).toHaveBeenCalledTimes(2)

  const repeated: AnalysisTransport = Object.assign(async () => ({...goAnalysis, strengths: ["english"]}), {
    structuredEnglishAudit: true as const,
    verifyGrounding: async () => proof,
  })
  await expect(analyzeJob(request, repeated)).rejects.toMatchObject({code: "invalid_output"})
})

for (const source of ["title", "description", "skills"] as const) {
  it.each(["english B2 required", "АНГЛИЙСКИЙ B2 обязателен"])(`admits sufficient English from ${source}, with foreign-language context: %s`, taskQuote => {
    const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Basic"}, job: {...detectedJob, description: "German A2 required.", [source]: source === "skills" ? [taskQuote] : taskQuote}, locale: "en", memory: []}
    const proof = {englishRequirementsComplete: true, englishRequirements: [{level: "B2", required: true, taskQuote}]}
    expect(englishAuditAllowsStrength(request, proof)).toBe(false)
    for (const englishLevel of ["Upper Intermediate", "Advanced"] as const) {
      expect(englishAuditAllowsStrength({...request, profile: {...request.profile, englishLevel}}, proof)).toBe(true)
    }
  })
}

it("does not borrow an English subject from another source for a bare CEFR quote", () => {
  const request: AnalysisRequest = {profile: defaultProfile, job: {...detectedJob, title: "English", description: "B2 required"}, locale: "en", memory: []}
  expect(englishAuditAllowsStrength(request, {englishRequirementsComplete: true, englishRequirements: [{level: "B2", required: true, taskQuote: "B2 required"}]})).toBe(false)
})

it.each([
  {englishLevel: "Basic" as const, bad: 100, corrected: 35, summary: "English A2 is below the required B2."},
  {englishLevel: "Advanced" as const, bad: 0, corrected: 90, summary: "English C1 meets the required B2."},
])("checks English breakdown without an English strength for $englishLevel", async ({englishLevel, bad, corrected, summary}) => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel}, job: {...detectedJob, description: "English B2 required"}, locale: "en", memory: []}
  const proof = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [{level: "B2" as const, required: true, taskQuote: request.job.description}]}
  const raw = {...goAnalysis, summary, strengths: [], risks: [], breakdown: {...goAnalysis.breakdown, english: bad}}
  const invalid: AnalysisTransport = Object.assign(vi.fn(async () => raw), {structuredEnglishAudit: true as const, verifyGrounding: vi.fn(async () => proof)})
  await expect(analyzeJob(request, invalid)).rejects.toMatchObject({code: "invalid_output"})
  expect(invalid).toHaveBeenCalledTimes(2)

  let generation = 0
  const recovery: AnalysisTransport = Object.assign(vi.fn(async () => generation++ === 0 ? raw : {...raw, breakdown: {...raw.breakdown, english: corrected}}), {
    structuredEnglishAudit: true as const, verifyGrounding: vi.fn(async () => proof),
  })
  const result = await analyzeJob(request, recovery)
  expect(result.strengths).toEqual([])
  expect(result.breakdown.english).toBe(corrected)
  expect(result.summary).toBe(summary)
  expect(result.score).toBe(raw.score)
  expect(recovery).toHaveBeenCalledTimes(2)
})

it.each(["Basic", "Advanced"] as const)("requires visible English comparison without a strength for %s", async englishLevel => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel}, job: {...detectedJob, description: "English B2 required"}, locale: "en", memory: []}
  const proof = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [{level: "B2" as const, required: true, taskQuote: request.job.description}]}
  const transport: AnalysisTransport = Object.assign(async () => ({...goAnalysis, strengths: [], risks: []}), {structuredEnglishAudit: true as const, verifyGrounding: async () => proof})
  await expect(analyzeJob(request, transport)).rejects.toMatchObject({code: "invalid_output"})
})

it.each([true, {supported: true, unsupportedClaims: []}])("requires independent extraction even with no English strength: %s", async proof => {
  const request: AnalysisRequest = {profile: defaultProfile, job: {...detectedJob, description: "English B2 required"}, locale: "en", memory: []}
  const transport: AnalysisTransport = Object.assign(async () => ({...goAnalysis, strengths: []}), {structuredEnglishAudit: true as const, verifyGrounding: async () => proof})
  await expect(analyzeJob(request, transport)).rejects.toMatchObject({code: "invalid_output"})
})

for (const englishLevel of ["Basic", "Upper Intermediate", "Advanced"] as const) {
  it.each([true, false])(`uses linked citations across fields for ${englishLevel} (English strength: %s)`, async selected => {
    const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel}, job: {...detectedJob, title: "English customer support specialist", description: "Required CEFR level B2 for customer calls."}, locale: "en", memory: []}
    const proof = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [{
      level: "B2" as const, required: true, taskQuote: request.job.description, taskSource: "description",
      languageContext: {source: "title", quote: request.job.title},
    }]}
    let generation = 0
    const summary = englishLevel === "Basic" ? "English A2 is below the required B2." : "English meets the required B2."
    const transport: AnalysisTransport = Object.assign(vi.fn(async () => ({...goAnalysis, summary, strengths: selected && generation++ === 0 ? ["english"] : [], breakdown: {...goAnalysis.breakdown, english: englishLevel === "Basic" ? 35 : 90}})), {
      structuredEnglishAudit: true as const, verifyGrounding: vi.fn(async () => proof),
    })
    const result = await analyzeJob(request, transport)
    expect(result.strengthEvidence?.some(fact => fact.id === "english")).toBe(selected && englishLevel !== "Basic")
    expect(result.summary).toBe(summary)
    expect(result.score).toBe(goAnalysis.score)
    expect(transport).toHaveBeenCalledTimes(selected && englishLevel === "Basic" ? 2 : 1)
    expect(result).not.toHaveProperty("languageContext")
  })
}

it.each([
  {taskSource: "title"}, {taskSource: "skills.99"}, {taskSource: null}, {languageContext: null},
  {languageContext: {source: "description", quote: "English customer support specialist"}},
  {languageContext: {source: "title", quote: "Invented English context"}},
  {languageContext: {source: "skills.0", quote: "German A2 required"}},
  {languageContext: {source: "skills.99", quote: "English customer support specialist"}},
  {taskQuote: "English customer support specialist Required CEFR level B2 for customer calls."},
  ...["skills.01", "skills.-1", "skills", "profile.englishLevel", "__proto__"].map(taskSource => ({taskSource})),
])("rejects invalid linked citations: %j", change => {
  const request: AnalysisRequest = {profile: defaultProfile, job: {...detectedJob, title: "English customer support specialist", description: "Required CEFR level B2 for customer calls.", skills: ["German A2 required"]}, locale: "en", memory: []}
  const item = {level: "B2", required: true, taskQuote: request.job.description, taskSource: "description", languageContext: {source: "title", quote: request.job.title}}
  expect(englishAuditAllowsStrength(request, {englishRequirementsComplete: true, englishRequirements: [{...item, ...change}]})).toBe(false)
})

it("accepts linked quotes within one original field", () => {
  const request: AnalysisRequest = {profile: defaultProfile, job: {...detectedJob, description: "English customer support. Required CEFR level B2."}, locale: "en", memory: []}
  expect(englishAuditAllowsStrength(request, {englishRequirementsComplete: true, englishRequirements: [{level: "B2", required: true, taskQuote: "Required CEFR level B2.", taskSource: "description", languageContext: {source: "description", quote: "English customer support."}}]})).toBe(true)
})

it.each([
  {taskSource: "skills.0", languageSource: "title"},
  {taskSource: "description", languageSource: "skills.0"},
])("accepts linked RU evidence from individual skills entries: %j", ({taskSource, languageSource}) => {
  const language = "Требуется английский для общения с клиентами"
  const level = "Требуемый уровень B2 для звонков"
  const job = {...detectedJob, title: language, description: level, skills: [taskSource === "skills.0" ? level : language]}
  const request: AnalysisRequest = {profile: defaultProfile, job, locale: "ru", memory: []}
  expect(englishAuditAllowsStrength(request, {englishRequirementsComplete: true, englishRequirements: [{level: "B2", required: true, taskQuote: level, taskSource, languageContext: {source: languageSource, quote: language}}]})).toBe(true)
})

it.each([
  "German A2 required", "German language proficiency: A2 required", "German (A2) required",
  "A2 German required", "A2 for German", "Немецкий A2 обязателен", "Уровень немецкого: A2",
  "A2 для немецкого", "French A2 required", "Spanish A2 required",
  "German (CEFR A2) required", "Немецкий на уровне A2",
  "German at an A2 level is required", "A2 in German is required", "German A2 (English B2 required)",
  "A2 in German is needed", "A2 in German would be mandatory",
])("rejects linked context for an explicit foreign CEFR subject: %s", async description => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Basic"}, job: {...detectedJob, title: "English B2 required", description}, locale: "en", memory: []}
  const proof = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [{
    level: "A2" as const, required: true, taskQuote: description, taskSource: "description", languageContext: {source: "title", quote: request.job.title},
  }]}
  expect(englishAuditAllowsStrength(request, proof)).toBe(false)
  for (const selected of [true, false]) {
    const transport: AnalysisTransport = Object.assign(vi.fn(async () => ({...goAnalysis, score: 100, summary: "English A2 meets the required A2.", strengths: selected ? ["english"] : [], breakdown: {...goAnalysis.breakdown, english: 100}})), {
      structuredEnglishAudit: true as const, verifyGrounding: vi.fn(async () => proof),
    })
    await expect(analyzeJob(request, transport)).rejects.toMatchObject({code: "invalid_output"})
    expect(transport).toHaveBeenCalledTimes(1)
    expect(transport.verifyGrounding).toHaveBeenCalledTimes(2)
  }
})

it.each([
  "Required CEFR level B2 for customer calls.", "B2 required for calls with German customers.",
  "German customers require B2 for calls.", "B2 for German customers.", "B2 for German-speaking clients.",
  "B2 for German-language school clients.",
])("preserves linked English requirements with customer context: %s", taskQuote => {
  const request: AnalysisRequest = {profile: defaultProfile, job: {...detectedJob, title: "English customer support specialist", description: taskQuote}, locale: "en", memory: []}
  expect(englishAuditAllowsStrength(request, {englishRequirementsComplete: true, englishRequirements: [{level: "B2", required: true, taskQuote, taskSource: "description", languageContext: {source: "title", quote: request.job.title}}]})).toBe(true)
})

it("recovers a false foreign-language link to the actual English mismatch", async () => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Basic"}, job: {...detectedJob, title: "English B2 required", description: "German A2 required"}, locale: "en", memory: []}
  const wrong = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [{level: "A2" as const, required: true, taskQuote: request.job.description, taskSource: "description", languageContext: {source: "title", quote: request.job.title}}]}
  const correct = {...wrong, englishRequirements: [{level: "B2" as const, required: true, taskQuote: request.job.title}]}
  const raw = {...goAnalysis, score: 100, strengths: ["english"], breakdown: {...goAnalysis.breakdown, english: 100}}
  const corrected = {...raw, score: 72, summary: "English A2 is below the required B2.", strengths: [], breakdown: {...raw.breakdown, english: 35}}
  let generation = 0
  let auditAttempt = 0
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => generation++ === 0 ? raw : corrected), {
    structuredEnglishAudit: true as const, verifyGrounding: vi.fn(async () => auditAttempt++ === 0 ? wrong : correct),
  })
  const result = await analyzeJob(request, transport)
  expect(result.strengths).toEqual([])
  expect(result.summary).toBe(corrected.summary)
  expect(result.score).toBe(72)
  expect(result.breakdown.english).toBe(35)
  expect(transport).toHaveBeenCalledTimes(2)
})

it.each([
  {description: "German A2 required", taskQuote: "A2 required", allowed: false},
  {description: "German (CEFR A2) required", taskQuote: "CEFR A2", allowed: false},
  {description: "Немецкий на уровне A2", taskQuote: "на уровне A2", allowed: false},
  {description: "A2 for German", taskQuote: "A2", allowed: false},
  {description: "German A2 for English-speaking clients.", taskQuote: "A2", allowed: false},
  {description: "German A2 for English-language school clients.", taskQuote: "A2", allowed: false},
  {description: "B2 for German-language school clients.", taskQuote: "B2", allowed: true},
])("checks CEFR source context beyond quote boundaries: $description", ({description, taskQuote, allowed}) => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: allowed ? "Advanced" : "Basic"}, job: {...detectedJob, title: "English for customer communications", description}, locale: "en", memory: []}
  expect(englishAuditAllowsStrength(request, {englishRequirementsComplete: true, englishRequirements: [{
    level: allowed ? "B2" : "A2", required: true, taskQuote, taskSource: "description", languageContext: {source: "title", quote: request.job.title},
  }]})).toBe(allowed)
})

it.each([
  {description: "German A2 required. English A2 required.", taskQuote: "A2 required.", allowed: true},
  {description: "German A2 required. A2 required for calls.", taskQuote: "A2 required", allowed: false},
  {description: "German A2 required. English A2 required.", taskQuote: "English A2 required.", allowed: true},
  {description: "English A2 required. English A2 required.", taskQuote: "A2 required.", allowed: true},
  {description: "German XA2 required.", taskQuote: "A2", allowed: false},
  {description: "German A2extended required.", taskQuote: "A2", allowed: false},
  {description: "German A2 required for an English role.", taskQuote: "A2 required for an English role.", allowed: false},
])("requires complete unambiguous source occurrences: $description / $taskQuote", ({description, taskQuote, allowed}) => {
  const request: AnalysisRequest = {profile: defaultProfile, job: {...detectedJob, title: "English customer support", description}, locale: "en", memory: []}
  expect(englishAuditAllowsStrength(request, {englishRequirementsComplete: true, englishRequirements: [{
    level: "A2", required: true, taskQuote, taskSource: "description", languageContext: {source: "title", quote: request.job.title},
  }]})).toBe(allowed)
})

it.each([
  {description: "English and German B2 required.", taskQuote: "B2 required."},
  {description: "Английский и немецкий B2 обязательны.", taskQuote: "B2 обязательны."},
  {description: "B2 English required.", taskQuote: "B2"},
  {description: "B2 German and English required.", taskQuote: "B2"},
  {description: "German A2 (English B2 required)", taskQuote: "English B2 required"},
  {description: "German A2 (English B2 required)", taskQuote: "German A2 (English B2 required)"},
  {description: "English B2 (German C1 required)", taskQuote: "English B2"},
  {description: "German B2 required. Required CEFR level B2 for calls.", taskQuote: "Required CEFR level B2 for calls."},
  {description: "B2 for German-language school clients.", taskQuote: "B2"},
])("publishes supported English source contexts: $description", async ({description, taskQuote}) => {
  const request: AnalysisRequest = {profile: defaultProfile, job: {...detectedJob, title: "English for customer communications", description}, locale: "en", memory: []}
  const raw = {...goAnalysis, strengths: ["english"]}
  const proof = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [{level: "B2" as const, required: true, taskQuote, taskSource: "description", languageContext: {source: "title", quote: request.job.title}}]}
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => raw), {structuredEnglishAudit: true as const, verifyGrounding: async () => proof})
  const result = await analyzeJob(request, transport)
  expect(result.strengthEvidence?.[0].id).toBe("english")
  expect(result.score).toBe(raw.score)
  expect(result.breakdown.english).toBe(raw.breakdown.english)
  expect(transport).toHaveBeenCalledTimes(1)
})

it.each([
  {taskSource: undefined, allowed: true}, {taskSource: "skills.0", allowed: true}, {taskSource: "title", allowed: false},
])("matches only complete source CEFR tokens: %j", ({taskSource, allowed}) => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Advanced"}, job: {...detectedJob, title: "English B2B copywriter", skills: ["English B2"]}, locale: "en", memory: []}
  expect(englishAuditAllowsStrength(request, {englishRequirementsComplete: true, englishRequirements: [{
    level: "B2", required: true, taskQuote: "English B2", taskSource,
  }]})).toBe(allowed)
})

it("publishes a complete English B2 skill while ignoring a B2B title fragment", async () => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Advanced"}, job: {...detectedJob, title: "English B2B copywriter", skills: ["English B2"]}, locale: "en", memory: []}
  const raw = {...goAnalysis, strengths: ["english"]}
  const proof = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [{level: "B2" as const, required: true, taskQuote: "English B2"}]}
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => raw), {structuredEnglishAudit: true as const, verifyGrounding: async () => proof})
  const result = await analyzeJob(request, transport)
  expect(result.strengthEvidence?.[0].id).toBe("english")
  expect(result.score).toBe(raw.score)
  expect(transport).toHaveBeenCalledTimes(1)
  expect(englishAuditAllowsStrength({...request, job: {...request.job, skills: []}}, proof)).toBe(false)
})

it.each(["German language skills at A2", "A2 in German (B1 preferred)", "German A2 (English should be at least B2)", "Unlisted language skills at A2"])("rejects an audit contradicting explicit English evidence: %s", description => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Basic"}, job: {...detectedJob, title: "English B2 required", description}, locale: "en", memory: []}
  expect(englishAuditAllowsStrength(request, {englishRequirementsComplete: true, englishRequirements: [{
    level: "A2", required: true, taskQuote: description, taskSource: "description", languageContext: {source: "title", quote: request.job.title},
  }]})).toBe(false)
})

it.each(["German language skills at A2", "A2 in German (B1 preferred)", "German A2 (English should be at least B2)"])("rechecks an ambiguous audit and fails closed on repeated conflict: %s", async description => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Basic"}, job: {...detectedJob, title: "English B2 required", description}, locale: "en", memory: []}
  const bad = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [{level: "A2" as const, required: true, taskQuote: description, taskSource: "description", languageContext: {source: "title", quote: request.job.title}}]}
  for (const selected of [true, false]) {
    const raw = {...goAnalysis, score: 100, summary: "English A2 meets A2.", strengths: selected ? ["english"] : [], breakdown: {...goAnalysis.breakdown, english: 100}}
    const transport: AnalysisTransport = Object.assign(vi.fn(async () => raw), {structuredEnglishAudit: true as const, verifyGrounding: vi.fn(async () => bad)})
    await expect(analyzeJob(request, transport)).rejects.toMatchObject({code: "invalid_output"})
    expect(transport).toHaveBeenCalledTimes(1)
    expect(transport.verifyGrounding).toHaveBeenCalledTimes(2)
    expect(vi.mocked(transport.verifyGrounding!).mock.calls[1][2]).toContain("B2")
  }
})

it.each(["Upper Intermediate", "Advanced"] as const)("keeps the original matching report after correcting only the audit: %s", async englishLevel => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel}, job: {...detectedJob, title: "English B2 required", description: "German language skills at A2"}, locale: "en", memory: []}
  const bad = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [{level: "A2" as const, required: true, taskQuote: request.job.description, taskSource: "description", languageContext: {source: "title", quote: request.job.title}}]}
  const good = {...bad, englishRequirements: [{level: "B2" as const, required: true, taskQuote: request.job.title}]}
  let auditAttempt = 0
  const raw = {...goAnalysis, strengths: ["english"]}
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => raw), {structuredEnglishAudit: true as const, verifyGrounding: vi.fn(async () => auditAttempt++ === 0 ? bad : good)})
  const result = await analyzeJob(request, transport)
  expect(result.strengthEvidence?.[0].id).toBe("english")
  expect(result.score).toBe(raw.score)
  expect(transport).toHaveBeenCalledTimes(1)
  expect(transport.verifyGrounding).toHaveBeenCalledTimes(2)
})

it.each(["Create English A2 posters.", "Create English C1 envelope labels.", "English B2 is not required."])("does not invent requirements or a missing-data penalty: %s", async description => {
  const request: AnalysisRequest = {profile: defaultProfile, job: {...detectedJob, description}, locale: "en", memory: []}
  const raw = {...goAnalysis, strengths: []}
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => raw), {structuredEnglishAudit: true as const, verifyGrounding: vi.fn(async () => ({supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: []}))})
  const result = await analyzeJob(request, transport)
  expect(result.score).toBe(raw.score)
  expect(transport).toHaveBeenCalledTimes(1)
  expect(transport.verifyGrounding).toHaveBeenCalledTimes(1)
})

it.each(["English B2 required", "English at least B2", "English minimum B2", "Английский не ниже B2"].flatMap(title => [false, true].map(includeLowerRequirement => ({title, includeLowerRequirement}))))("does not let a preferred entry weaken an explicit mandatory English minimum: $title (extra A2: $includeLowerRequirement)", async ({title, includeLowerRequirement}) => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Basic"}, job: {...detectedJob, title, description: "German language skills at A2"}, locale: "en", memory: []}
  const proof = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [
    {level: "A2" as const, required: true, taskQuote: request.job.description, taskSource: "description", languageContext: {source: "title", quote: request.job.title}},
    {level: "B2" as const, required: false, taskQuote: request.job.title},
  ]}
  if (!includeLowerRequirement) proof.englishRequirements.shift()
  expect(englishAuditAllowsStrength(request, proof)).toBe(false)
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => ({...goAnalysis, strengths: ["english"]})), {structuredEnglishAudit: true as const, verifyGrounding: vi.fn(async () => proof)})
  await expect(analyzeJob(request, transport)).rejects.toMatchObject({code: "invalid_output"})
  expect(transport).toHaveBeenCalledTimes(1)
  expect(transport.verifyGrounding).toHaveBeenCalledTimes(2)
})

it("does not turn a negated English skill into a mandatory floor", async () => {
  const request: AnalysisRequest = {profile: defaultProfile, job: {...detectedJob, skills: ["English B2 is not required"]}, locale: "en", memory: []}
  const raw = {...goAnalysis, strengths: []}
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => raw), {structuredEnglishAudit: true as const, verifyGrounding: vi.fn(async () => ({supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: []}))})
  const result = await analyzeJob(request, transport)
  expect(result.score).toBe(raw.score)
  expect(transport.verifyGrounding).toHaveBeenCalledTimes(1)
})

it.each([
  "Nice-to-have: English at least C1", "Optional: English at least C1", "Английский не ниже C1 будет плюсом",
  "Nice to have: English at least C1", "English at least C1 preferred", "English minimum C1 preferred",
  "English not below C1 desired", "Желателен английский не ниже C1", "Английский не ниже C1 желателен",
  "Nice to have:\nEnglish at least C1", "English C1 preferred",
].flatMap(preference => [false, true].flatMap(skill => [false, true].map(selected => ({preference, skill, selected})))))("does not promote preferred C1 above mandatory B2: $preference (skill: $skill, selected: $selected)", async ({preference, skill, selected}) => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Upper Intermediate"}, job: {...detectedJob, title: "English B2 required", description: preference, skills: skill ? ["English C1"] : []}, locale: "en", memory: []}
  const proof = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [
    {level: "B2" as const, required: true, taskQuote: request.job.title},
    {level: "C1" as const, required: false, taskQuote: preference},
  ]}
  expect(englishAuditAllowsStrength(request, proof)).toBe(true)
  const raw = {...goAnalysis, strengths: selected ? ["english"] : [], summary: "English B2 meets the required B2."}
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => raw), {structuredEnglishAudit: true as const, verifyGrounding: vi.fn(async () => proof)})
  const result = await analyzeJob(request, transport)
  expect(result.score).toBe(raw.score)
  expect(result.breakdown.english).toBe(raw.breakdown.english)
  expect(result.strengthEvidence?.some(fact => fact.id === "english") ?? false).toBe(selected)
  expect(transport).toHaveBeenCalledTimes(1)
  expect(transport.verifyGrounding).toHaveBeenCalledTimes(1)
})

it.each([
  "English B2 required, English at least C1 preferred.",
  "Nice to have: English at least C1. English B2 required.",
  "English B2 required; желателен английский не ниже C1.",
  "English B2 required with preferred C1",
  "English B2 required and C1 preferred",
])("scopes preference context to its own grade: %s", description => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Upper Intermediate"}, job: {...detectedJob, title: "Customer support", description, skills: ["English C1"]}, locale: "en", memory: []}
  const proof = {englishRequirementsComplete: true, englishRequirements: [
    {level: "B2" as const, required: true, taskQuote: description},
    {level: "C1" as const, required: false, taskQuote: description},
  ]}
  expect(englishAuditAllowsStrength(request, proof)).toBe(true)
  proof.englishRequirements[0].required = false
  expect(englishAuditConflict(request, proof)).toContain("effective minimum")
})

it.each([
  {title: "English at least B2", description: "German C1 preferred", skills: [], levels: ["B2"]},
  {title: "Customer support", description: "German C1 preferred", skills: ["English C1"], levels: ["C1"]},
  {title: "English C1 required", description: "English C1 preferred", skills: [], levels: ["C1"]},
  {title: "English B2 required", description: "English C1", skills: ["English C1"], levels: ["B2", "C1"]},
])("does not weaken unrelated mandatory evidence: $title / $description", ({title, description, skills, levels}) => {
  const request: AnalysisRequest = {profile: defaultProfile, job: {...detectedJob, title, description, skills}, locale: "en", memory: []}
  const proof = {englishRequirementsComplete: true, englishRequirements: levels.map(level => ({level, required: false, taskQuote: level === "B2" ? title : skills[0] ?? title}))}
  expect(englishAuditConflict(request, proof)).toContain("effective minimum")
})

it.each(["English B2 required with preferred C1", "English B2 required and C1 preferred", "C1 preferred"])("does not let a bare skill override a linked preference: %s", description => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Upper Intermediate"}, job: {...detectedJob, title: "English B2 required", description, skills: ["English C1"]}, locale: "en", memory: []}
  const proof = {englishRequirementsComplete: true, englishRequirements: [
    {level: "B2" as const, required: true, taskQuote: request.job.title},
    {level: "C1" as const, required: false, taskQuote: description, taskSource: "description", languageContext: {source: "title", quote: request.job.title}},
  ]}
  expect(englishAuditAllowsStrength(request, proof)).toBe(true)
  proof.englishRequirements[0].required = false
  expect(englishAuditConflict(request, proof)).toContain("effective minimum")
})

it.each([false, true])("rechecks an audit that transfers another language/paper role to English (paper: %s)", async paper => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Basic"}, job: {...detectedJob, title: "English A2 required", description: paper ? "Print size: B2 preferred" : "German C1 preferred\nEnglish B2 required", skills: paper ? ["English B2"] : []}, locale: "en", memory: []}
  const proof = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [
    {level: "A2" as const, required: true, taskQuote: request.job.title},
    {level: "B2" as const, required: false, taskQuote: paper ? "English B2" : "English B2 required"},
  ]}
  const raw = {...goAnalysis, score: 100, strengths: ["english"], breakdown: {...goAnalysis.breakdown, english: 100}}
  const transport: AnalysisTransport = Object.assign(vi.fn(async () => raw), {structuredEnglishAudit: true as const, verifyGrounding: vi.fn(async () => proof)})
  await expect(analyzeJob(request, transport)).rejects.toMatchObject({code: "invalid_output"})
  expect(transport).toHaveBeenCalledTimes(1)
  expect(transport.verifyGrounding).toHaveBeenCalledTimes(2)
})

it.each(["Print size: B2 preferred", "English A2 required. Print size: B2 preferred", "English A2 required\nPrint size: B2 preferred", "English A2 required and Print size: B2 preferred"])("does not use a linked paper quote as contextual English role evidence: %s", description => {
  const request: AnalysisRequest = {profile: {...defaultProfile, englishLevel: "Basic"}, job: {...detectedJob, title: "English A2 required", description, skills: ["English B2"]}, locale: "en", memory: []}
  const proof = {englishRequirementsComplete: true, englishRequirements: [
    {level: "A2" as const, required: true, taskQuote: request.job.title},
    {level: "B2" as const, required: false, taskQuote: request.job.description, taskSource: "description", languageContext: {source: "skills.0", quote: "English B2"}},
  ]}
  expect(englishAuditConflict(request, proof)).toContain("effective minimum")
  expect(englishAuditAllowsStrength(request, proof)).toBe(false)
})
