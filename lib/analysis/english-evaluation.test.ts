import { expect, it } from "vitest"
import { defaultProfile } from "@/lib/mock-data"
import { englishEvaluationCases, assessEnglishExtraction } from "./__eval__/english-audit"
import corpus from "@/test-fixtures/english-audit-regressions.json"
import { englishAuditSchema } from "./english-audit"

it.each(englishEvaluationCases)("semantic reference fixture is internally consistent: $id", item => {
  const request = {profile: {...defaultProfile, ...item.profileData, englishLevel: item.profile}, job: item.job, locale: "en" as const, memory: []}
  const reference = {supported: item.evaluation.reportSupported ?? true, englishRequirementsComplete: item.evaluation.complete, englishRequirements: item.evaluation.englishRequirements}
  expect(assessEnglishExtraction(request, item.evaluation, reference)).toMatchObject({passed: true})
})

// A fake but source-grounded, semantically wrong audit is a model-quality case.
// This does not claim that backend can interpret or correct its task language.
it.each(corpus.filter(item => item.contractExpected.strengthAllowed && !item.accepted))("quality reference catches the old semantic counterexample: $id", item => {
  const request = {profile: {...defaultProfile, englishLevel: item.profile as typeof defaultProfile.englishLevel}, job: {...item.job, id: item.id}, locale: "en" as const, memory: []}
  expect(assessEnglishExtraction(request, item.evaluation, item.contractAudit).passed).toBe(false)
})

it("distinguishes missing structure from a wrong English priority", () => {
  const item = corpus.find(item => item.id === "mandatory-minimum-4")!
  const request = {profile: defaultProfile, job: {...item.job, id: item.id}, locale: "en" as const, memory: []}
  expect(assessEnglishExtraction(request, item.evaluation, {supported: true})).toMatchObject({schemaValid: false, passed: false})
  expect(assessEnglishExtraction(request, item.evaluation, item.contractAudit)).toMatchObject({schemaValid: true, requirementsAgree: false, passed: false})
})

it.each(["немецкий B2 желателен", "B2"])("does not accept an unrelated fragment of a broad reference: %s", taskQuote => {
  const item = englishEvaluationCases.find(item => item.id === "coordinated-3-Advanced")!
  const request = {profile: {...defaultProfile, englishLevel: item.profile}, job: item.job, locale: "en" as const, memory: []}
  const requirements = structuredClone(item.evaluation.englishRequirements) as {level: string; taskQuote: string}[]
  requirements.find(requirement => requirement.level === "B2")!.taskQuote = taskQuote
  const output = {englishRequirementsComplete: true, englishRequirements: requirements}
  expect(assessEnglishExtraction(request, item.evaluation, output)).toMatchObject({schemaValid: true, sourceGrounded: true, requirementsAgree: true, evidenceAgrees: false, passed: false})
})


it.each(["английский B2", "Обязателен английский C1 (немецкий B2 желателен). Для чтения требуется английский B2."])("accepts citations containing the annotated English requirement anchor: %s", taskQuote => {
  const item = englishEvaluationCases.find(item => item.id === "coordinated-3-Advanced")!
  const request = {profile: {...defaultProfile, englishLevel: item.profile}, job: item.job, locale: "en" as const, memory: []}
  const requirements = structuredClone(item.evaluation.englishRequirements) as {level: string; taskQuote: string}[]
  requirements.find(requirement => requirement.level === "B2")!.taskQuote = taskQuote
  expect(assessEnglishExtraction(request, item.evaluation, {englishRequirementsComplete: true, englishRequirements: requirements})).toMatchObject({passed: true})
})

it("binds each level citation to its own annotated language context", () => {
  const item = englishEvaluationCases.find(item => item.id === "coordinated-3-Advanced")!
  const request = {profile: {...defaultProfile, englishLevel: item.profile}, job: item.job, locale: "en" as const, memory: []}
  const reference = {englishRequirementsComplete: true, englishRequirements: structuredClone(item.evaluation.englishRequirements)}
  const parsed = (reference.englishRequirements as {level: string; languageContext: {source: string; quote: string}}[])
  parsed.find(requirement => requirement.level === "B2")!.languageContext = {...parsed.find(requirement => requirement.level === "C1")!.languageContext}
  expect(assessEnglishExtraction(request, item.evaluation, reference)).toMatchObject({sourceGrounded: true, requirementsAgree: true, evidenceAgrees: false, passed: false})
})

it("matches repeated grades to distinct annotated citation/context pairs regardless of order", () => {
  const requirements = ["English B2 for calls", "English B2 for reading"].map(quote => ({level: "B2" as const, required: true, taskQuote: quote, taskSource: "description", languageContext: {source: "description", quote}}))
  const request = {profile: defaultProfile, job: {...corpus[0].job, id: "paired-modalities", description: requirements.map(item => item.taskQuote).join(". ")}, locale: "en" as const, memory: []}
  const reference = {complete: true, englishRequirements: requirements, evidenceReferences: requirements.map((item, requirementIndex) => ({level: item.level, required: item.required, source: item.taskSource, quote: item.taskQuote, requirementIndex}))}
  const assess = (items: typeof requirements) => assessEnglishExtraction(request, reference, {englishRequirementsComplete: true, englishRequirements: items})
  expect(assess([...requirements].reverse()).passed).toBe(true)
  expect(assess([requirements[0], {...requirements[1], languageContext: requirements[0].languageContext}])).toMatchObject({sourceGrounded: true, evidenceAgrees: false, passed: false})
  expect(assess([requirements[0], requirements[0]])).toMatchObject({evidenceAgrees: false, passed: false})
})


it.each([
  {level: false, context: true}, {level: true, context: false}, {level: true, context: true},
])("accepts omission of a final period in an otherwise identical citation: %j", change => {
  const item = englishEvaluationCases.find(item => item.id === "test_linked_citations_can_share_a_source_without_a_single_combined_quote:0")!
  const request = {profile: {...defaultProfile, ...item.profileData, englishLevel: item.profile}, job: item.job, locale: "en" as const, memory: []}
  const proof = englishAuditSchema.parse({englishRequirementsComplete: true, englishRequirements: structuredClone(item.evaluation.englishRequirements)})
  if (change.level) proof.englishRequirements[0].taskQuote = "Required CEFR level B2"
  if (change.context) proof.englishRequirements[0].languageContext.quote = "English customer support"
  expect(assessEnglishExtraction(request, item.evaluation, proof)).toMatchObject({sourceGrounded: true, evidenceAgrees: true, passed: true})
})

it("does not treat a longer word as the same context after omitting punctuation", () => {
  const requirements = [{level: "B2" as const, required: true, taskQuote: "English B2 required", taskSource: "description", languageContext: {source: "description", quote: "English customer support."}}]
  const request = {profile: defaultProfile, job: {...corpus[0].job, id: "citation-boundary", description: "English B2 required. English customer support. English customer supportive."}, locale: "en" as const, memory: []}
  const reference = {complete: true, englishRequirements: requirements}
  const proof = {englishRequirementsComplete: true, englishRequirements: [{...requirements[0], languageContext: {source: "description", quote: "English customer supportive"}}]}
  expect(assessEnglishExtraction(request, reference, proof)).toMatchObject({sourceGrounded: true, evidenceAgrees: false, passed: false})
})
