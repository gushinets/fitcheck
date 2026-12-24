import type { FitAnalysis, AnalysisRequest } from "@/lib/types"

export class AnalysisNormalizationError extends Error {}

export function normalizeAnalysis(analysis: FitAnalysis, request?: AnalysisRequest): FitAnalysis {
  const unverified = analysis.unverifiedRequirements ?? []
  const identities = unverified.map(item => JSON.stringify([item.field, item.requirement.trim().toLowerCase().replace(/\s+/g, " ")]))
  if (new Set(identities).size !== identities.length) {
    throw new AnalysisNormalizationError("Duplicate unverified requirements must be regenerated before publication")
  }
  for (const item of unverified) {
    const unknown = request && (item.field === "workFormats" ? !request.profile.workFormats.length : request.profile[item.field] == null)
    if (!request || !unknown || ![request.job.title, request.job.description, request.job.experienceLevel ?? "", ...request.job.skills].some(source => source.includes(item.taskQuote))) {
      throw new AnalysisNormalizationError("Unverified requirements must quote the task and refer to an unknown profile field")
    }
  }
  if (analysis.score >= 70 && unverified.some(item => item.important) && (!analysis.fitCondition?.trim() || !analysis.risks.length)) {
    throw new AnalysisNormalizationError("Important unverified requirements require a GO fitCondition")
  }
  return {
    ...analysis,
    ...(analysis.score < 70 ? { fitCondition: null } : {}),
    status: analysis.score >= 70 ? "GO" : "NO_GO",
  }
}

export type AuditedRequirement = NonNullable<FitAnalysis["unverifiedRequirements"]>[number] & {reportIndex: number | null; englishRequirementIndex?: number | null}

export function needsRequirementAudit(request: AnalysisRequest): boolean {
  return request.profile.experienceYears == null || request.profile.englishLevel == null || !request.profile.workFormats.length
}

/** The auditor matches meanings; code checks a source-backed bijection. */
export function validateRequirementCoverage(report: FitAnalysis, checked: AuditedRequirement[] | undefined, request: AnalysisRequest): FitAnalysis {
  if (!checked) {
    if (needsRequirementAudit(request)) throw new AnalysisNormalizationError("Independently enumerate unverifiedRequirements in the audit")
    return report
  }
  const generated = report.unverifiedRequirements ?? []
  const indices = checked.map(item => item.reportIndex)
  if (indices.some(index => index == null) || new Set(indices).size !== indices.length || indices.length !== generated.length || indices.some(index => index! < 0 || index! >= generated.length)) {
    throw new AnalysisNormalizationError("Every audit requirement must match exactly one distinct reportIndex")
  }
  for (const item of checked) {
    const target = generated[item.reportIndex!]
    if (item.field !== target.field || item.important !== target.important) throw new AnalysisNormalizationError("Audit and report disagree on requirement field or importance")
  }
  return normalizeAnalysis({...report, unverifiedRequirements: checked.map(item => ({field: item.field, requirement: item.requirement, taskQuote: item.taskQuote, important: item.important}))}, request)
}
