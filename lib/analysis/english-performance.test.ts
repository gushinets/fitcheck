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
