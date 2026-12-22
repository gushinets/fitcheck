import { expect, it } from "vitest"
import { requiredEnglishRank } from "./english"

const cases: [string, number][] = [
  ["English level: B2", 4],
  ["Английский на уровне B2", 4],
  ["B2+ English", 4],
  ["English: at least B2", 4],
  ["English proficiency (B2)", 4],
  ["Английский: не ниже B2", 4],
  ["English B2 required, English C1 preferred", 4],
  ["English B2 required and English C1 preferred", 4],
  ["English C1 preferred; English B2 required", 4],
  ["Preferred: C1 English; required: B2 English", 4],
  ["English C1 required; English B2 preferred", 5],
  ["English C1 preferred", 5],
  ["Необязательный английский C1; английский B2 обязателен", 4],
  ["Not required: C1 English; required: B2 English", 4],
  ["English B2 required, German C1 required", 4],
  ["English A2 required", 2],
]
it.each(cases)("recognizes the required English rank in %s", (text, rank) => {
  expect(requiredEnglishRank([text])).toBe(rank)
})
it("combines task sources without making a preferred higher level mandatory", () => {
  expect(requiredEnglishRank(["English C1 preferred", "English B2 required"])).toBe(4)
})
