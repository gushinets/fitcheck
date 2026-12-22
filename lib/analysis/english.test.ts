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
  ["English C1 (preferred); English B2 required", 4],
  ["Английский C1 (желателен); английский B2 обязателен", 4],
  ["English preferred at C1; English B2 required", 4],
  ["English B2 required and German C1 preferred", 4],
  ["German C1 required and English B2 required", 4],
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

it.each(["English at B2 level", "English must be at least B2", "Английский язык не ниже B2"])("recognizes B2 without a connector whitelist: %s", text => {
  expect(requiredEnglishRank([text])).toBe(4)
})
it.each([
  "Обязателен английский C1 (немецкий B2 желателен). Для чтения требуется английский B2.",
  "English C1 required (German B2 preferred). English B2 required for reading.",
  "English C1 required [German B2 preferred]; English B2 required for reading.",
])("isolates another language's nested preference: %s", text => {
  expect(requiredEnglishRank([text])).toBe(5)
})

it("does not treat an unbound English/CEFR reference as an absent requirement", () => {
  expect(requiredEnglishRank(["English is required. The role also mentions level B2."])).toBeNull()
  expect(requiredEnglishRank(["English required", "Level B2"])).toBeNull()
})
