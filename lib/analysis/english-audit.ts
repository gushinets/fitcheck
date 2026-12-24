import { z } from "zod"
import type { AnalysisRequest, FitAnalysis } from "@/lib/types"
import { unverifiedRequirementSchema, MAX_ANALYSIS_REQUIREMENTS } from "./schema"

const ranks = { A1: 1, A2: 2, B1: 3, B2: 4, C1: 5, C2: 6 }
const profileRanks = { Basic: 2, Intermediate: 3, "Upper Intermediate": 4, Advanced: 5, Fluent: 6 }
const cefrToken = /(?<![\p{L}\p{N}_])([ABC][12])(?![\p{L}\p{N}_])/giu

const taskSourceSchema = z.string().trim().min(1).max(32).regex(/^(?:title|description|skills\.(?:0|[1-9][0-9]*))$/)
export const englishRequirementSchema = z.object({
  level: z.enum(["A1", "A2", "B1", "B2", "C1", "C2"]),
  required: z.boolean(),
  taskQuote: z.string().trim().min(1).max(500),
  taskSource: taskSourceSchema,
  languageContext: z.object({source: taskSourceSchema, quote: z.string().trim().min(1).max(500)}).strict(),
}).strict()
export const englishAuditSchema = z.object({
  englishRequirementsComplete: z.boolean(),
  englishRequirements: z.array(englishRequirementSchema).max(MAX_ANALYSIS_REQUIREMENTS),
})
export type EnglishAudit = z.infer<typeof englishAuditSchema>


export const auditedRequirementSchema = unverifiedRequirementSchema.extend({
  reportIndex: z.number().int().min(0).max(MAX_ANALYSIS_REQUIREMENTS - 1).nullable(),
  englishRequirementIndex: z.number().int().min(0).max(MAX_ANALYSIS_REQUIREMENTS - 1).nullable().optional(),
})
const unverifiedAuditSchema = z.object({unverifiedRequirements: z.array(auditedRequirementSchema).max(MAX_ANALYSIS_REQUIREMENTS)})


function sourceEvidence(request: AnalysisRequest) {
  const sources = new Map<string, string>([["title", request.job.title], ["description", request.job.description], ...request.job.skills.map((skill, index): [string, string] => [`skills.${index}`, skill])])
  const tokens = new Map([...sources].map(([field, source]) => [field, [...source.matchAll(new RegExp(cefrToken.source, "giu"))]]))
  return {sources, tokens}
}

function* citedTokenPositions(source: string, quote: string, level: string, tokens: RegExpMatchArray[]): Generator<number> {
  const starts: number[] = []
  for (let offset = source.indexOf(quote); offset >= 0; offset = source.indexOf(quote, offset + 1)) starts.push(offset)
  if (!starts.length) return
  let cursor = 0
  for (const token of tokens) {
    while (cursor + 1 < starts.length && starts[cursor + 1] <= token.index!) cursor += 1
    if (token[1].toUpperCase() === level && starts[cursor] <= token.index! && token.index! + token[0].length <= starts[cursor] + quote.length) yield token.index!
  }
}

function citesCompleteToken(source: string, quote: string, level: string, tokens: RegExpMatchArray[]): boolean {
  return citedTokenPositions(source, quote, level, tokens).next().value != null
}

function extractionConflict(proof: unknown, evidence: ReturnType<typeof sourceEvidence>): string | undefined {
  const parsed = englishAuditSchema.safeParse(proof)
  if (!parsed.success || !parsed.data.englishRequirementsComplete) return "Independently complete the structured English audit against every original task field."
  const identities = new Set<string>()
  for (const item of parsed.data.englishRequirements) {
    if (![...item.taskQuote.matchAll(new RegExp(cefrToken.source, "giu"))].some(token => token[1].toUpperCase() === item.level)) return "Cite the complete CEFR token in the requirement quote."
    const fields = [...evidence.sources].filter(([field]) => item.taskSource == null || item.taskSource === field)
    if (!fields.some(([field, source]) => citesCompleteToken(source, item.taskQuote, item.level, evidence.tokens.get(field)!))) return "Cite an exact original task source and complete CEFR token; a B2B fragment is not CEFR evidence."
    const context = item.languageContext
    if (context && (item.taskSource == null || !(evidence.sources.get(context.source) ?? "").includes(context.quote))) return "Linked evidence requires taskSource and an exact context quote in its named original field."
    const identity = JSON.stringify([item.level, item.required, item.taskSource ?? null, item.taskQuote, context ? [context.source, context.quote] : null])
    if (identities.has(identity)) return "Correct duplicate English requirement evidence."
    identities.add(identity)
  }
  return undefined
}

/** Lexical source facts only; extraction evaluation does not audit report links. */
export function englishAuditSourceConflict(request: AnalysisRequest, proof: unknown): string | undefined {
  return extractionConflict(proof, sourceEvidence(request))
}

export function englishAuditConflict(request: AnalysisRequest, proof: unknown): string | undefined {
  const evidence = sourceEvidence(request)
  const conflict = extractionConflict(proof, evidence)
  if (conflict || request.profile.englishLevel != null) return conflict
  const english = englishAuditSchema.parse(proof).englishRequirements
  const parsed = unverifiedAuditSchema.safeParse(proof)
  if (!parsed.success) return "Return the audited unverifiedRequirements list for unknown English."
  const linked = new Set<number>()
  for (const item of parsed.data.unverifiedRequirements) {
    const index = item.englishRequirementIndex
    if (index == null) continue
    if (item.field !== "englishLevel" || index >= english.length || linked.has(index)) return "Correct distinct englishRequirementIndex links in unverifiedRequirements."
    const requirement = english[index], source = evidence.sources.get(requirement.taskSource)!, tokens = evidence.tokens.get(requirement.taskSource)!
    const anchors = [...citedTokenPositions(source, requirement.taskQuote, requirement.level, tokens)]
    const cited = new Set(citedTokenPositions(source, item.taskQuote, requirement.level, tokens))
    if (!anchors.length || anchors.some(anchor => !cited.has(anchor))) return "The unverified quote must cover the same original CEFR occurrence(s) in the linked taskSource; narrow an ambiguous extraction quote."
    linked.add(index)
  }
  return linked.size === english.length ? undefined : "Every extracted English requirement needs its own linked unverifiedRequirements item."
}

export const englishAuditInstructions = "Always independently return englishRequirementsComplete and englishRequirements from all original title/description/skills, even for unknown profiles; [] establishes no minimum. You classify language ownership, required/preferred, negation, headings/lists, modalities, cross-field links and completeness, distinguishing candidate proficiency from client/content language, other languages, paper sizes and B2B. Read beyond quotes; interpret skills in full context. Every entry needs level A1..C2, required, literal taskQuote containing that level, taskSource (title/description/skills.N, zero-based) and languageContext {source,quote} linking the same English requirement; inline links may repeat. Basic=A2, Intermediate=B1, Upper Intermediate=B2, Advanced=C1, Fluent=C2. Compare highest required, else highest preference. Independently check English even without an english strength. Explain known comparisons and controlling CEFR in summary/risks; a verified strength suffices for a match. Reject missing comparisons, unsupported strengths, full English fit for mandatory mismatch or zero fit for met minimum. Literal citations alone do not prove semantic correctness."

function englishComparison(request: AnalysisRequest, proof: unknown) {
  const parsed = englishAuditSchema.safeParse(proof)
  if (!parsed.success || !parsed.data.englishRequirementsComplete) return undefined
  if (englishAuditConflict(request, proof)) return undefined
  const required: number[] = [], preferred: number[] = []
  for (const item of parsed.data.englishRequirements) {
    const target = item.required ? required : preferred
    target.push(ranks[item.level])
  }
  return {required, minimum: (required.length || preferred.length) ? Math.max(...(required.length ? required : preferred)) : undefined, rank: request.profile.englishLevel ? profileRanks[request.profile.englishLevel] : undefined, empty: !parsed.data.englishRequirements.length}
}

export function englishAuditAllowsStrength(request: AnalysisRequest, proof: unknown): boolean {
  const comparison = englishComparison(request, proof)
  return !!comparison && !comparison.empty && comparison.rank != null && comparison.minimum != null && comparison.rank >= comparison.minimum
}

export function englishAuditAllowsReport(request: AnalysisRequest, report: FitAnalysis, proof: unknown): boolean {
  const selected = report.strengthEvidence?.some(fact => fact.id === "english") ?? false
  const comparison = englishComparison(request, proof)
  if (!comparison) return false
  if (comparison.minimum == null) return !selected
  if (comparison.rank == null) return !selected && !!report.unverifiedRequirements?.some(item => item.field === "englishLevel")
  const meets = comparison.rank >= comparison.minimum
  if (selected && !meets) return false
  if (comparison.required.length && !meets && (report.breakdown.english === 100 || report.score === 100)) return false
  if (meets && report.breakdown.english === 0) return false
  return true
}

/** Publish provenance from the validated audit, never the provisional fact. */
export function englishAuditTaskFields(request: AnalysisRequest, proof: unknown): string[] {
  const audit = englishAuditSchema.parse(proof)
  const rank = request.profile.englishLevel ? profileRanks[request.profile.englishLevel] : undefined
  if (rank == null) return []
  return [...new Set(audit.englishRequirements.filter(item => ranks[item.level] <= rank).flatMap(item => [item.taskSource, item.languageContext.source]))]
}
