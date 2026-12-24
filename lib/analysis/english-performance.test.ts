// @vitest-environment node

import { execFileSync } from "node:child_process"
import { readFileSync } from "node:fs"
import ts from "typescript"
import { it } from "vitest"

it("bounds annotation parsing without letting ReDoS hang the test runner", () => {
  // Run the real parser in a killable child, with the same compiler used by
  // the project. A synchronous exponential regex defeats in-process timeouts.
  const parser = ts.transpileModule(readFileSync(new URL("./english.ts", import.meta.url), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const checks = `
    const assert = require("node:assert/strict")
    const cases = [
      ["minimum B2", 4],
      ["at least B2", 4],
      ["не ниже B2", 4],
      ["level ".repeat(1000) + "!", 0],
      ["level ".repeat(1000) + "! B2", null],
      ["at least ".repeat(1000) + "! B2", null],
      ["level ".repeat(1000) + "B2", 4],
    ]
    for (const [annotation, expected] of cases) {
      assert.equal(exports.requiredEnglishRank(["English (" + annotation + ")"]), expected)
    }
  `
  execFileSync(process.execPath, ["-e", parser + checks], { timeout: 5000, stdio: "pipe" })
}, 10_000)

it("bounds source indexing and repeated quote matching at input limits", () => {
  const compile = (name: string) => ts.transpileModule(readFileSync(new URL(name, import.meta.url), "utf8"), {
    compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022},
  }).outputText
  const script = `
    const assert = require("node:assert/strict")
    const subjects = {}, audit = {}, currency = {}, schemas = {}
    new Function("require", "exports", ${JSON.stringify(compile("../currency.ts"))})(require, currency)
    new Function("require", "exports", ${JSON.stringify(compile("./schema.ts"))})(name => name === "@/lib/currency" ? currency : require(name), schemas)
    new Function("exports", ${JSON.stringify(compile("./english.ts"))})(subjects)
    subjects.requiredEnglishRank = () => { throw new Error("legacy parser called") }
    new Function("require", "exports", ${JSON.stringify(compile("./english-audit.ts"))})(name => name === "./schema" ? schemas : name === "./english" ? subjects : require(name), audit)
    const cases = [
      ["German A2 required. English B2 required. ".repeat(450), "English B2 required.", "B2", true, true],
      ["A2 ".repeat(6500), "A2 ".repeat(160).trim(), "A2", true, true],
      ["German (" + "CEFR ".repeat(2000) + "A2) required.", "A2", "A2", true, true],
      ["English C1 preferred. ".repeat(900), "English C1 preferred.", "C1", true, false],
      ["Nice to have:\\nEnglish C1\\n".repeat(700), "English C1", "C1", true, false],
      ["C1" + " is".repeat(5000) + " preferred", "C1", "C1", true, false],
      ["English support. " + "A2 ".repeat(6400), "A2 ".repeat(160).trim(), "A2", true, false],
    ]
    for (const [source, quote, level, allowed, required] of cases) {
      const request = {profile: {englishLevel: "Advanced"}, job: {title: "English abcdefghijklmnopqrstuvwxyz", description: source, skills: []}}
      const item = {level, required, taskQuote: quote, taskSource: "description", languageContext: {source: "title", quote: "English support"}}
      assert.equal(audit.englishAuditAllowsStrength(request, {englishRequirementsComplete: true, englishRequirements: Array.from({length: 20}, (_, index) => ({...item, languageContext: {source: "title", quote: request.job.title.slice(0, index + 9)}}))}), allowed)
    }
  `
  execFileSync(process.execPath, ["-e", script], {timeout: 5000, stdio: "pipe"})
}, 10_000)
