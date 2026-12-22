import { expect, it } from "vitest"
import { detectedJob } from "@/lib/mock-data"
import { analysisRequestSchema } from "./schema"
import { groundingEvaluationProfile, proficiencyEvaluationProfile } from "./live-fixtures"

it.each([
  ["lead-generation", groundingEvaluationProfile],
  ["shopify", groundingEvaluationProfile],
  ["skill proficiency", proficiencyEvaluationProfile],
])("validates the live %s profile offline before any provider call", (_name, profile) => {
  const parsed = analysisRequestSchema.parse({profile, job: detectedJob, locale: "en", memory: []})
  expect(new Set(parsed.profile.skills.map(skill => skill.toLowerCase())).size).toBeGreaterThanOrEqual(3)
})
