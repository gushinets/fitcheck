/** Test/evaluation tooling only. No application import may depend on this module.
 * References are human fixture annotations, never an NLP oracle in admission.
 */
import { englishAuditSchema, englishAuditConflict } from "../english-audit"
import type { AnalysisRequest, EnglishLevel, FreelancerProfile } from "@/lib/types"
import corpus from "@/test-fixtures/english-audit-regressions.json"
import legacyData from "@/test-fixtures/english-audit-evaluation-legacy.json"

export interface EvidenceRef { source: string; quote: string }
export interface EvaluationReference {
  complete: boolean
  reportSupported?: boolean
  englishRequirements: unknown[]
  subjectReferences?: EvidenceRef[]
  evidenceReferences?: {level: string; required: boolean; source: string; quote: string}[]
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

export function assessEnglishExtraction(request: AnalysisRequest, reference: EvaluationReference, output: unknown) {
  const parsed = englishAuditSchema.safeParse(output)
  const expected = englishAuditSchema.parse({englishRequirementsComplete: reference.complete, englishRequirements: reference.englishRequirements})
  const signature = (items: typeof expected.englishRequirements) => items.map(item => `${item.level}:${item.required}`).sort().join("|")
  const schemaValid = parsed.success
  const completeAgrees = parsed.success && parsed.data.englishRequirementsComplete === expected.englishRequirementsComplete
  const requirementsAgree = parsed.success && signature(parsed.data.englishRequirements) === signature(expected.englishRequirements)
  // Facts can be checked even when an auditor declares semantic uncertainty.
  const sourceGrounded = parsed.success && !englishAuditConflict(request, {...parsed.data, englishRequirementsComplete: true})
  const evidenceAgrees = parsed.success && parsed.data.englishRequirements.every(item => {
    const refs = reference.evidenceReferences ?? expected.englishRequirements.map(gold => ({level: gold.level, required: gold.required, source: gold.taskSource, quote: gold.taskQuote}))
    // The candidate must contain an annotated anchor. Arbitrary fragments
    // inside a broad reference do not establish the same requirement.
    const levelRef = refs.some(ref => ref.level === item.level && ref.required === item.required && ref.source === item.taskSource && item.taskQuote.includes(ref.quote))
    const context = item.languageContext
    const subjects = reference.subjectReferences ?? expected.englishRequirements.map(gold => gold.languageContext)
    const subjectRef = subjects.some(ref => ref.source === context.source && context.quote.includes(ref.quote))
    return levelRef && subjectRef
  })
  const reportAgrees = reference.reportSupported == null || (typeof output === "object" && output !== null && "supported" in output && output.supported === reference.reportSupported)
  return {schemaValid, completeAgrees, requirementsAgree, sourceGrounded, evidenceAgrees, reportAgrees,
    passed: schemaValid && completeAgrees && requirementsAgree && sourceGrounded && evidenceAgrees && reportAgrees}
}
