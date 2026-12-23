import { z } from "zod"
import type { AnalysisRequest } from "@/lib/types"
import { englishAuditSchema } from "./english-audit"
import { unverifiedRequirementSchema } from "./schema"
import { needsRequirementAudit } from "./normalize"

export const auditedRequirementSchema = unverifiedRequirementSchema.extend({
  reportIndex: z.number().int().min(0).max(9).nullable(),
})

export function groundingAuditSchemaFor(request: AnalysisRequest) {
  const base = z.object({
    supported: z.boolean(),
    unsupportedClaims: z.array(z.string().trim().min(1).max(500)).max(10),
    fitConditionSupported: z.boolean().default(false),
    ...englishAuditSchema.shape,
  })
  return needsRequirementAudit(request)
    ? base.extend({unverifiedRequirements: z.array(auditedRequirementSchema).max(10)})
    : base
}
