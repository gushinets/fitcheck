import type { FreelancerProfile } from "@/lib/types"

// Shared with offline validation so opt-in evaluations cannot silently drift
// behind the same readiness rules that run before any provider request.
export const proficiencyEvaluationProfile: FreelancerProfile = {
  specialization: "Automation developer",
  skills: ["Make.com", "n8n", "Git"],
  experienceYears: 3,
  preferredRate: 25,
  workFormats: ["remote"],
  englishLevel: "Advanced",
}

export const groundingEvaluationProfile: FreelancerProfile = {
  ...proficiencyEvaluationProfile,
  specialization: "Make.com automation specialist",
  rateCurrency: "USD",
  skillLevels: { "make.com": "primary", n8n: "basic" },
}
