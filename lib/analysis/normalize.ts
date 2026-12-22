import type { FitAnalysis, AnalysisRequest } from "@/lib/types"

export class AnalysisNormalizationError extends Error {}

export function normalizeAnalysis(analysis: FitAnalysis, request?: AnalysisRequest): FitAnalysis {
  const unverified = analysis.unverifiedRequirements ?? []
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
