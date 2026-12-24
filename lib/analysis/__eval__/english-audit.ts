/** Test/evaluation tooling only. No application import may depend on this module.
 * References are human fixture annotations, never an NLP oracle in admission.
 */
import { englishAuditSchema, englishAuditSourceConflict } from "../english-audit"
import { defaultProfile } from "@/lib/mock-data"
import type { AnalysisRequest, EnglishLevel, FreelancerProfile } from "@/lib/types"
import corpus from "@/test-fixtures/english-audit-regressions.json"
import legacyData from "@/test-fixtures/english-audit-evaluation-legacy.json"

export interface EvidenceRef { source: string; quote: string }
export interface EvaluationReference {
  complete: boolean
  reportSupported?: boolean
  englishRequirements: unknown[]
  subjectReferences?: EvidenceRef[]
  evidenceReferences?: {level: string; required: boolean; source: string; quote: string; requirementIndex?: number}[]
}
export interface EvaluationCase {
  id: string
  profile: EnglishLevel | null
  profileData?: FreelancerProfile
  locale?: "en" | "ru"
  job: AnalysisRequest["job"]
  evaluation: EvaluationReference
  contractAudit?: unknown
  candidateAudits?: unknown[]
}
interface Patch {set: Record<string, unknown>; omit: string[]}
function restore(base: Record<string, unknown>, patch: Patch): Record<string, unknown> {
  const value = {...base, ...patch.set}
  for (const key of patch.omit) delete value[key]
  return value
}
const legacy = legacyData as unknown as {bases: {job: Record<string, unknown>; profile: Record<string, unknown>}; cases: (Omit<EvaluationCase, "job"> & {jobPatch: Patch; profilePatch: Patch})[]}
export const englishEvaluationCases: EvaluationCase[] = [
  ...corpus as unknown as EvaluationCase[],
  ...legacy.cases.map(item => ({...item, job: restore(legacy.bases.job, item.jobPatch) as unknown as AnalysisRequest["job"], profileData: restore(legacy.bases.profile, item.profilePatch) as unknown as FreelancerProfile})),
]

/** Shared by offline consistency checks and the opt-in live audit. */
export function englishEvaluationRequest(item: EvaluationCase): AnalysisRequest {
  return {profile: {...defaultProfile, ...item.profileData, englishLevel: item.profile},
    job: item.job, locale: item.locale ?? "en", memory: []}
}

// A final full stop may be omitted from an otherwise identical citation.
// This does not admit shorter phrases or word prefixes; source checks stay exact.
function containsAnnotatedQuote(quote: string, anchor: string): boolean {
  return quote.includes(anchor) || (anchor.endsWith(".") && quote === anchor.slice(0, -1))
}

/** Match complete citation/context pairs bijectively to annotated requirements. */
function coversEveryReference(candidates: number[][], count: number): boolean {
  if (candidates.length !== count) return false
  const assigned = new Map<number, number>()
  function assign(candidate: number, visited: Set<number>): boolean {
    for (const reference of candidates[candidate]) {
      if (visited.has(reference)) continue
      visited.add(reference)
      const previous = assigned.get(reference)
      if (previous == null || assign(previous, visited)) {
        assigned.set(reference, candidate)
        return true
      }
    }
    return false
  }
  return candidates.every((_, index) => assign(index, new Set()))
}

export function assessEnglishExtraction(request: AnalysisRequest, reference: EvaluationReference, output: unknown) {
  const parsed = englishAuditSchema.safeParse(output)
  const expected = englishAuditSchema.parse({englishRequirementsComplete: reference.complete, englishRequirements: reference.englishRequirements})
  const signature = (items: typeof expected.englishRequirements) => items.map(item => `${item.level}:${item.required}`).sort().join("|")
  const schemaValid = parsed.success
  const completeAgrees = parsed.success && parsed.data.englishRequirementsComplete === expected.englishRequirementsComplete
  const requirementsAgree = parsed.success && signature(parsed.data.englishRequirements) === signature(expected.englishRequirements)
  // Facts can be checked even when an auditor declares semantic uncertainty.
  const sourceGrounded = parsed.success && !englishAuditSourceConflict(request, {...parsed.data, englishRequirementsComplete: true})
  const refs = reference.evidenceReferences ?? expected.englishRequirements.map((gold, requirementIndex) => ({
    level: gold.level, required: gold.required, source: gold.taskSource, quote: gold.taskQuote, requirementIndex,
  }))
  const candidates = parsed.success ? parsed.data.englishRequirements.map(item => refs.flatMap(ref => {
    if (ref.level !== item.level || ref.required !== item.required || ref.source !== item.taskSource || !containsAnnotatedQuote(item.taskQuote, ref.quote)) return []
    // Existing annotations have unique (level, required) identities. Ambiguous
    // inventories need an explicit reference index, never a global subject pool.
    const indices = ref.requirementIndex == null
      ? expected.englishRequirements.flatMap((gold, index) => gold.level === ref.level && gold.required === ref.required ? [index] : [])
      : [ref.requirementIndex]
    if (indices.length !== 1 || !Number.isInteger(indices[0]) || indices[0] < 0) return []
    const index = indices[0], gold = expected.englishRequirements[index]
    const context = item.languageContext
    return gold && gold.level === item.level && gold.required === item.required &&
      context.source === gold.languageContext.source && containsAnnotatedQuote(context.quote, gold.languageContext.quote) ? [index] : []
  })) : []
  const evidenceAgrees = parsed.success && coversEveryReference(candidates, expected.englishRequirements.length)
  const reportAgrees = reference.reportSupported == null || (typeof output === "object" && output !== null && "supported" in output && output.supported === reference.reportSupported)
  return {schemaValid, completeAgrees, requirementsAgree, sourceGrounded, evidenceAgrees, reportAgrees,
    passed: schemaValid && completeAgrees && requirementsAgree && sourceGrounded && evidenceAgrees && reportAgrees}
}
