import type { FlagReviewRequest, IntegrityDto, IntegrityFlagDto, IntegrityQuestionDto, TurnDto } from "../types/api"

export interface IntegrityPanelProps {
  readonly integrity: IntegrityDto | null
  readonly turns: readonly TurnDto[]
  readonly origin: string
  readonly practice: boolean
  readonly busyFlag: string | null
  readonly deleting: boolean
  readonly fileUrl: (name: string) => string
  readonly snapshotUrl: (name: string) => string
  readonly onReview: (flagId: string, payload: Omit<FlagReviewRequest, "flag_id">) => Promise<unknown>
  readonly onDelete: () => Promise<boolean>
}

/** Small pure helpers for timers, integrity flags and comparisons. */

export function formatClock(seconds: number | null | undefined): string {
  if (typeof seconds !== "number" || !Number.isFinite(seconds)) return "—"
  const whole = Math.max(0, Math.round(seconds))
  const mins = Math.floor(whole / 60)
  const secs = whole % 60
  return `${mins}:${String(secs).padStart(2, "0")}`
}

export function formatDuration(seconds: number | null | undefined): string {
  if (typeof seconds !== "number" || !Number.isFinite(seconds)) return "—"
  const whole = Math.max(0, Math.round(seconds))
  if (whole < 60) return `${whole} s`
  const mins = Math.floor(whole / 60)
  const secs = whole % 60
  return secs ? `${mins} m ${secs} s` : `${mins} m`
}

export function avgSeconds(values: readonly (number | null | undefined)[]): number | null {
  const usable = values.filter((value): value is number => typeof value === "number" && Number.isFinite(value))
  if (!usable.length) return null
  return Math.round((usable.reduce((sum, value) => sum + value, 0) / usable.length) * 10) / 10
}

export function severityRank(flag: IntegrityFlagDto): number {
  if (flag.severity === "flag") return 0
  if (flag.severity === "notice") return 1
  return 2
}

export function sortFlags(flags: readonly IntegrityFlagDto[] | undefined): IntegrityFlagDto[] {
  return [...(flags ?? [])].sort((a, b) => {
    const bySeverity = severityRank(a) - severityRank(b)
    if (bySeverity !== 0) return bySeverity
    return String(a.time ?? "").localeCompare(String(b.time ?? ""))
  })
}

export function flagCounts(integrity: IntegrityDto | null | undefined): {
  flagged: number
  notices: number
  open: number
  reviewed: number
} {
  const flags = integrity?.flags ?? []
  const flagged = flags.filter((flag) => flag.severity === "flag").length
  const notices = flags.filter((flag) => flag.severity === "notice").length
  const reviewed = flags.filter((flag) => flag.review && flag.review.status !== "open").length
  return { flagged, notices, open: flags.length - reviewed, reviewed }
}

export type IntegritySeverityFilter = "all" | "flags" | "notices"

export interface IntegrityFlagGroups {
  readonly flags: readonly IntegrityFlagDto[]
  readonly notices: readonly IntegrityFlagDto[]
  readonly info: readonly IntegrityFlagDto[]
}

/** Split sorted flags into primary flags, notices and info hints. */
export function groupFlags(flags: readonly IntegrityFlagDto[] | undefined): IntegrityFlagGroups {
  const sorted = sortFlags(flags)
  return {
    flags: sorted.filter((flag) => flag.severity === "flag"),
    notices: sorted.filter((flag) => flag.severity === "notice"),
    info: sorted.filter((flag) => flag.severity !== "flag" && flag.severity !== "notice"),
  }
}

/** Filter flags for the reviewer view; "notices" covers notice and info severity. */
export function filterFlags(
  flags: readonly IntegrityFlagDto[] | undefined,
  filter: IntegritySeverityFilter,
): IntegrityFlagDto[] {
  const grouped = groupFlags(flags)
  if (filter === "flags") return [...grouped.flags]
  if (filter === "notices") return [...grouped.notices, ...grouped.info]
  return [...grouped.flags, ...grouped.notices, ...grouped.info]
}

export function averageQuestionSeconds(questions: readonly IntegrityQuestionDto[] | undefined): number | null {
  return avgSeconds((questions ?? []).map((row) => row.duration_seconds))
}

export function integritySummaryLine(integrity: IntegrityDto | null | undefined): string {
  const summary = integrity?.summary as Record<string, unknown> | undefined
  if (!summary) return "No integrity data was recorded for this run."
  const flagged = typeof summary.flagged === "number" ? summary.flagged : 0
  const avg = typeof summary.average_question_seconds === "number" ? summary.average_question_seconds : null
  const parts = [
    flagged === 1 ? "1 flag" : `${flagged} flags`,
    avg === null ? "no timing" : `${formatClock(avg)} average per question`,
  ]
  return parts.join(" · ")
}

export function remainingQuestions(maxQuestions: number, answered: number): number {
  return Math.max(0, maxQuestions - answered)
}
