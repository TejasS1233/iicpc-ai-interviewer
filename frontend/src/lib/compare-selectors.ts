import type { JobFitEntryDto } from "../types/api"
import type { CompareRuleItem } from "../types/components"

export const RANKING_RULES: readonly CompareRuleItem[] = [
  { order: 1, title: "Authorship verdict", detail: "Author, Inconclusive, Not author" },
  { order: 2, title: "Share of projects authored", detail: "Higher first" },
  { order: 3, title: "Sum of three skill levels", detail: "Higher first" },
  { order: 4, title: "Sum of job requirement levels", detail: "Higher first" },
  { order: 5, title: "Projects marked Not author", detail: "Fewer first" },
  { order: 6, title: "Candidate ID", detail: "Ascending" },
]

/**
 * Computes a representative 1–4 job-fit level from assessed job_fit entries,
 * or null when no requirements have been assessed yet.
 */
export function computeJobFitLevel(jobFit: readonly JobFitEntryDto[] | undefined): number | null {
  if (!Array.isArray(jobFit) || jobFit.length === 0) return null
  const assessed = jobFit
    .map((entry) => entry.level)
    .filter((lvl): lvl is number => typeof lvl === "number" && Number.isFinite(lvl))
  if (assessed.length === 0) return null
  const avg = assessed.reduce((sum, val) => sum + val, 0) / assessed.length
  return Math.max(1, Math.min(4, Math.round(avg)))
}
