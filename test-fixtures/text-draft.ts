import type { VacancyDraft } from "@/lib/web/types"

export async function textDraft(text: string): Promise<VacancyDraft> {
  return { id: "text-draft", sourceMode: "text", title: "Backend role", description: text,
    rawSource: text, skills: ["Python"], updatedAt: "2026-12-24T10:00:00Z" }
}
