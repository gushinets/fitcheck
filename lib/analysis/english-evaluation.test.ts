import { expect, it } from "vitest"
import { defaultProfile } from "@/lib/mock-data"
import { englishEvaluationCases, assessEnglishExtraction } from "./__eval__/english-audit"
import corpus from "@/test-fixtures/english-audit-regressions.json"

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
