// @vitest-environment node
// Same opt-in Vitest/OpenAI evaluation mechanism as the existing live suites.
import { describe, expect, it } from "vitest"
import { defaultProfile, goAnalysis } from "@/lib/mock-data"
import { createOpenAITransport } from "./openai"
import { englishEvaluationCases, assessEnglishExtraction } from "./__eval__/english-audit"

const enabled = process.env.FITCHECK_RUN_LIVE_EVAL === "1" && process.env.FITCHECK_RUN_ENGLISH_EVAL === "1"
describe.skipIf(!enabled)("DEV-1053 opt-in semantic extraction evaluation (paid)", () => {
  it("scores only explicitly selected reference cases against the real auditor", async () => {
    if (!process.env.OPEN_AI_KEY) throw new Error("OPEN_AI_KEY is required")
    const ids = (process.env.FITCHECK_ENGLISH_EVAL_CASE_IDS ?? "").split(",").map(id => id.trim()).filter(Boolean)
    if (!ids.length) throw new Error("Select explicit FITCHECK_ENGLISH_EVAL_CASE_IDS before any paid call")
    const selected = ids.map(id => {
      const item = englishEvaluationCases.find(item => item.id === id)
      if (!item) throw new Error("Unknown evaluation case: " + id)
      return item
    })
    for (const item of selected) {
      const request = {profile: {...defaultProfile, ...item.profileData, englishLevel: item.profile}, job: item.job, locale: item.locale ?? "en" as const, memory: []}
      // Evaluation targets the existing audit only. No preliminary stage is
      // inserted into the application and no reference labels reach the model.
      const transport = createOpenAITransport({apiKey: process.env.OPEN_AI_KEY, model: process.env.OPEN_AI_MODEL})
      const output = await transport.verifyGrounding!(request, {...goAnalysis, strengthEvidence: [], strengths: [], summary: "Independently audit the English comparison.", unverifiedRequirements: []})
      const assessment = assessEnglishExtraction(request, {...item.evaluation, reportSupported: undefined}, output)
      console.info(JSON.stringify({caseId: item.id, scope: "extraction only; report support not evaluated", ...assessment}))
      expect(assessment.passed).toBe(true)
    }
  }, 180_000)
})
