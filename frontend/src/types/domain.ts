import type { RunListEntryDto, EvidenceRef, RepoInputDto } from "./api"

export type VerdictKey = "author" | "inconclusive" | "not_author" | "unknown"

export type OverviewRangeKey = "7d" | "14d" | "30d" | "all"

export type RunsFilterVerdict = "all" | VerdictKey

export type RunsFilterOrigin = "all" | "ui" | "harness"

export type ThemeMode = "dark" | "light"

export type InterviewRole = "interviewer" | "viewee"

export type ReportTabKey = "overview" | "evidence" | "job_fit" | "transcript" | "integrity"

export type SettingsSectionKey =
  | "workspace"
  | "appearance"
  | "scoring"
  | "verdicts"
  | "limits"
  | "documentation"

export type SetupStepKey = "resume" | "job" | "repos" | "review"

export type InputMethodKey = "upload" | "paste" | "path"

export interface NormalizedRunEntry {
  readonly raw: RunListEntryDto
  readonly id: string
  readonly origin: "ui" | "harness" | string
  readonly name: string
  readonly candidate: string
  readonly role: string
  readonly mode: string
  readonly createdIso: string
  readonly createdMs: number | null
  readonly verdictKey: VerdictKey
  readonly verdictLabel: string
  readonly summary: string
  readonly turns: number
  readonly verifiedClaims: number
  readonly contradictedClaims: number
  readonly unverifiableClaims: number
  readonly totalClaims: number
  readonly jobFitAssessed: number
  readonly jobFitTotal: number
}

export interface DailyActivityBucket {
  readonly dateKey: string
  readonly dayLabel: string
  readonly count: number
  readonly isLatest: boolean
}

export interface VerdictMixItem {
  readonly key: Exclude<VerdictKey, "unknown">
  readonly label: string
  readonly count: number
  readonly percentage: number
}

export interface OverviewMetrics {
  readonly rangeKey: OverviewRangeKey
  readonly rangeLabel: string
  readonly dateSpanLabel: string
  readonly totalCompleted: number
  readonly dailyBuckets: readonly DailyActivityBucket[]
  readonly maxBucketCount: number
  readonly verdictMix: readonly VerdictMixItem[]
  readonly recentRuns: readonly NormalizedRunEntry[]
}

export interface CitationRequest {
  readonly scope: "run" | "session"
  readonly id: string
  readonly reference: EvidenceRef
  readonly label: string
  readonly kind: "answer" | "commit" | "code" | "resume" | "job_description" | "build" | "unknown"
}

export interface SetupDraft {
  readonly resumePath: string
  readonly resumeFileName: string
  readonly resumeText: string
  readonly resumePages: string
  readonly resumeReviewPath: string
  readonly resumeMethod: InputMethodKey
  readonly jobPath: string
  readonly jobFileName: string
  readonly jobText: string
  readonly jobMethod: InputMethodKey
  readonly mode: "copilot" | "ai_only"
  readonly role: InterviewRole
  readonly repos: readonly RepoInputDto[]
  readonly fetchRemote: boolean
  readonly questionLimitSeconds: number
  readonly totalLimitMinutes: number
  readonly extraTimePercent: number
  readonly linkTtlHours: number
  readonly cameraEnabled: boolean
  readonly sttEnabled: boolean
  readonly practice: boolean
}

export interface PaletteItem {
  readonly id: string
  readonly group: "Pages" | "Actions" | "Active" | "Recent runs"
  readonly label: string
  readonly subtitle: string
  readonly hash: string
  readonly icon: "overview" | "new" | "runs" | "compare" | "settings" | "run" | "session" | "theme"
  readonly action?: () => void
}

export interface InterviewSavedSummary {
  readonly answersGraded: number
  readonly areasCovered: number
  readonly projectsReviewed: number
  readonly endedEarly: boolean
}

export interface JobDescriptionMeta {
  readonly title: string
  readonly subtitle: string
  readonly basename: string | null
  readonly savedDateLabel: string | null
}

export interface JobDescriptionCitationContext {
  readonly selectedRequirement: string
  readonly priority: string | null
  readonly assessmentLabel: string | null
  readonly positionLabel: string | null
  readonly relatedHeading: string
  readonly relatedRequirements: readonly string[]
  readonly meta: JobDescriptionMeta
}

export type SafeMarkdownInline =
  | { readonly kind: "text"; readonly value: string }
  | { readonly kind: "bold"; readonly value: string }
  | { readonly kind: "code"; readonly value: string }

export type SafeMarkdownBlock =
  | { readonly kind: "heading"; readonly level: 1 | 2 | 3; readonly inlines: readonly SafeMarkdownInline[] }
  | { readonly kind: "list"; readonly items: readonly (readonly SafeMarkdownInline[])[] }
  | { readonly kind: "paragraph"; readonly inlines: readonly SafeMarkdownInline[] }
