import { expect, it } from "vitest"
import cases from "../../test-fixtures/english-requirements.json"
import { defaultProfile, detectedJob } from "@/lib/mock-data"
import { buildStrengthEvidence } from "./grounding"
import { requiredEnglishRank } from "./english"

it.each(cases)("recognizes English requirements: $texts", ({texts, rank}) => {
  expect(requiredEnglishRank(texts)).toBe(rank)
})

for (const [englishLevel, profileRank] of [["Basic", 2], ["Upper Intermediate", 4], ["Advanced", 5]] as const) {
  it.each(cases)(`grounds ${englishLevel} strengths: $texts`, ({texts, rank}) => {
    const description = texts.join("\n")
    const facts = buildStrengthEvidence({profile: {...defaultProfile, englishLevel}, job: {...detectedJob, title: "Build a dashboard", description, skills: []}, locale: "en", memory: []})
    const eligible = /English|английск/i.test(description) && rank !== null && profileRank >= rank
    expect(facts.some(fact => fact.id === "english")).toBe(eligible)
  })
}
