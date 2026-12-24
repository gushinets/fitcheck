import { z } from "zod"
import type { AnalysisRequest } from "@/lib/types"
import { englishAuditSchema, auditedRequirementSchema } from "./english-audit"
import { MAX_ANALYSIS_REQUIREMENTS } from "./schema"
import { needsRequirementAudit } from "./normalize"

export { auditedRequirementSchema } from "./english-audit"

export function groundingAuditSchemaFor(request: AnalysisRequest) {
  const base = z.object({
    supported: z.boolean(),
    unsupportedClaims: z.array(z.string().trim().min(1).max(500)).max(10),
    fitConditionSupported: z.boolean().default(false),
    ...englishAuditSchema.shape,
  })
  return needsRequirementAudit(request)
    ? base.extend({unverifiedRequirements: z.array(auditedRequirementSchema).max(MAX_ANALYSIS_REQUIREMENTS)})
    : base
}
