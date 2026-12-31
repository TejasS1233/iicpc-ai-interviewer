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

/**
 * How many job requirements were actually assessed out of the total. Shown
 * beside the job-fit meter so a level averaged over one of five requirements
 * is never mistaken for full coverage or an overall fit score.
 */
export function jobFitCoverage(jobFit: readonly JobFitEntryDto[] | undefined): {
  assessed: number
  total: number
} {
  if (!Array.isArray(jobFit)) return { assessed: 0, total: 0 }
  const assessed = jobFit.filter(
    (entry) => typeof entry.level === "number" && Number.isFinite(entry.level),
  ).length
  return { assessed, total: jobFit.length }
}

export function formatJobFitCoverage(jobFit: readonly JobFitEntryDto[] | undefined): string {
  const { assessed, total } = jobFitCoverage(jobFit)
  if (total === 0) return "no requirements"
  return `${assessed} of ${total} assessed`
}
