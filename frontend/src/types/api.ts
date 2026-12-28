export interface MetaModelInfo {
  readonly configured: boolean
  readonly hint: string
}

export interface CacheStats {
  readonly entries?: number
  readonly max_entries?: number
  readonly hits?: number
  readonly misses?: number
  readonly path?: string
  readonly [key: string]: unknown
}

export interface WorkspaceConstants {
  readonly rubric_pass: number
  readonly rubric_partial: number
  readonly rubric_min_hits: number
  readonly author_min_verified: number
  readonly not_author_contradictions: number
}

export interface MetaSamplePaths {
  readonly resume?: string
  readonly job?: string
}

export interface MetaResponse {
  readonly name: string
  readonly tagline: string
  readonly version: string
  readonly max_questions: number
  readonly offline: boolean
  readonly bind: string
  readonly runs_dir: string
  readonly harness_dir: string
  readonly model: MetaModelInfo
  readonly cache: CacheStats
  readonly sample: MetaSamplePaths
  readonly constants: WorkspaceConstants
}

export interface ClaimsCounts {
  readonly verified: number
  readonly contradicted: number
  readonly unverifiable: number
}

export interface RunListEntryDto {
  readonly id: string
  readonly origin: "ui" | "harness" | string
  readonly name: string
  readonly candidate: string
  readonly mode: string
  readonly created: string
  readonly verdict: string
  readonly summary: string
  readonly role: string
  readonly turns: number
  readonly claims: ClaimsCounts
  readonly job_fit_assessed: number
  readonly job_fit_total: number
}

export interface RunsListResponse {
  readonly runs: readonly RunListEntryDto[]
}

export interface EvidenceRef {
  readonly kind?: string
  readonly type?: string
  readonly path?: string
  readonly file?: string
  readonly repo?: string
  readonly commit?: string
  readonly sha?: string
  readonly lines?: readonly [number, number] | string
  readonly line?: number
  readonly start_line?: number
  readonly end_line?: number
  readonly start?: number
  readonly end?: number
  readonly turn?: number
  readonly question?: number
  readonly quote?: string
  readonly snippet?: string
  readonly section?: string
  readonly label?: string
  readonly title?: string
  readonly source?: string
  readonly [key: string]: unknown
}

export interface SkillLevelDto {
  readonly level: number | null
  readonly reason?: string
  readonly evidence?: readonly EvidenceRef[]
  readonly confidence?: number | string
  readonly [key: string]: unknown
}

export interface JobFitEntryDto {
  readonly requirement: string
  readonly level: number | null
  readonly reason?: string
  readonly evidence?: readonly EvidenceRef[]
  readonly [key: string]: unknown
}

export interface ProjectReportDto {
  readonly name: string
  readonly verdict: string
  readonly reason?: string
  readonly language?: string
  readonly commits?: number
  readonly tests?: number
  readonly verified?: number
  readonly total?: number
  readonly change_verdict?: readonly string[]
  readonly evidence?: readonly EvidenceRef[]
  readonly [key: string]: unknown
}

export interface ReportRule {
  readonly name: string
  readonly threshold?: unknown
  readonly raw_value?: unknown
  readonly source?: string
  readonly verdict?: string
}

export interface ReportDto {
  readonly heuristics?: readonly ReportRule[]
  readonly ingestion?: { readonly resume?: {
    readonly confidence?: number
    readonly warnings?: readonly string[]
    readonly needs_confirmation?: number
  } }
  readonly verdict?: string
  readonly summary?: string
  readonly role?: { readonly title?: string; readonly [key: string]: unknown }
  readonly skills?: Record<string, SkillLevelDto | undefined>
  readonly job_fit?: readonly JobFitEntryDto[]
  readonly projects?: readonly ProjectReportDto[]
  readonly evidence?: readonly EvidenceRef[]
  readonly methods?: Record<string, unknown>
  readonly fairness?: Record<string, unknown>
  readonly certificates?: Record<string, unknown>
  readonly certificate_summary?: Record<string, unknown>
  readonly report_certificate?: Record<string, unknown> | null
  readonly report_certificate_summary?: Record<string, unknown>
  readonly integrity?: Record<string, unknown>
  readonly [key: string]: unknown
}

export interface BriefClaimDto {
  readonly certificate?: Record<string, unknown>
  readonly claim?: string
  readonly status?: string
  readonly evidence?: readonly EvidenceRef[]
  readonly ablation?: {
    readonly fragile?: boolean
    readonly single_point?: {
      readonly evidence?: EvidenceRef
      readonly effect?: string
    }
    readonly [key: string]: unknown
  }
  readonly [key: string]: unknown
}

export interface BriefStatementDto {
  readonly text?: string
  readonly evidence?: readonly EvidenceRef[]
  readonly [key: string]: unknown
}

export interface BriefProjectDto {
  readonly overview?: string
  readonly metrics?: {
    readonly commit_shape?: { readonly commits?: number }
    readonly tests?: { readonly test_functions?: number }
  }
  readonly name?: string
  readonly path?: string
  readonly url?: string
  readonly commit?: string
  readonly head?: string
  readonly ref?: string
  readonly language?: string
  readonly commits?: number
  readonly tests?: number
  readonly claims?: readonly BriefClaimDto[]
  readonly statements?: readonly BriefStatementDto[]
  readonly [key: string]: unknown
}

export interface ResumeProjectDto {
  readonly id?: string
  readonly name?: string
  readonly descriptor?: string
  readonly dates?: string
  readonly url?: string
  readonly repo?: string | null
  readonly claims?: readonly string[]
  readonly quotes?: readonly string[]
}

export interface BriefDto {
  readonly candidate?: string
  readonly summary?: string
  readonly role?: { readonly title?: string; readonly [key: string]: unknown }
  readonly projects?: readonly BriefProjectDto[]
  readonly resume_projects?: readonly ResumeProjectDto[]
  readonly skills?: readonly string[]
  readonly warnings?: readonly string[]
  readonly [key: string]: unknown
}

export interface TurnDto {
  readonly number: number
  readonly question: string
  readonly answer: string
  readonly assessment: string
  readonly follow_up?: string | null
  readonly evidence: readonly EvidenceRef[]
  readonly level: number | null
  readonly seconds?: number | null
  readonly area?: string
  readonly project?: string
  readonly reader?: Record<string, unknown>
  readonly [key: string]: unknown
}

export interface SourceEntryDto {
  readonly path?: string
  readonly branch?: string
  readonly commit?: string
  readonly scope?: string
  readonly [key: string]: unknown
}

export interface RunDetailResponse {
  readonly run: {
    readonly id: string
    readonly folder: string
    readonly candidate: string
    readonly interview_mode: string
    readonly mode: string
    readonly failure: unknown
    readonly has_data: boolean
  }
  readonly origin: "ui" | "harness" | string
  readonly created: string
  readonly validation: Record<string, unknown>
  readonly latency: Record<string, unknown>
  readonly brief: BriefDto
  readonly notes: Record<string, unknown>
  readonly report: ReportDto
  readonly turns: readonly TurnDto[]
  readonly resume: string
  readonly job_description: string
  readonly model_note: string
  readonly meta: Record<string, unknown>
  readonly sources: Record<string, SourceEntryDto>
}

export interface CodeEvidenceLineDto {
  readonly number: number
  readonly text: string
}

export interface CodeEvidenceResponse {
  readonly kind: "code"
  readonly title: string
  readonly lines: readonly CodeEvidenceLineDto[]
  readonly highlight: readonly [number, number]
}

export interface TextEvidenceResponse {
  readonly kind: "commit" | "build" | "resume" | "job_description"
  readonly title: string
  readonly text: string
  readonly highlight_quote?: string
}

export interface AnswerEvidenceResponse {
  readonly kind: "answer"
  readonly title: string
  readonly turn: number
  readonly question: string
  readonly answer: string
  readonly assessment?: string
}

export interface ErrorEvidenceResponse {
  readonly error: string
}

export type EvidenceResponse =
  | CodeEvidenceResponse
  | TextEvidenceResponse
  | AnswerEvidenceResponse
  | ErrorEvidenceResponse

export interface UploadRequest {
  readonly filename: string
  readonly content_base64: string
}

export interface UploadResponse {
  readonly path: string
  readonly filename?: string
  readonly size?: number
}

export interface ResumeParseRequest {
  readonly path?: string
  readonly text?: string
  readonly pages?: string
  readonly review_path?: string
}

export interface ResumeParseResponse {
  readonly path?: string
  readonly name: string
  readonly contact: string
  readonly source: string
  readonly confidence: number
  readonly reviewed: boolean
  readonly warnings: readonly string[]
  readonly needs_confirmation: readonly string[]
  readonly skills: readonly string[]
  readonly links: readonly string[]
  readonly projects: readonly Record<string, unknown>[]
  readonly experiences: readonly Record<string, unknown>[]
  readonly items: readonly Record<string, unknown>[]
  readonly sections: Record<string, number>
  readonly review: Record<string, unknown>
  readonly text_chars: number
  readonly text_preview: string
  readonly needs_pages?: boolean
  readonly page_count?: number
  readonly [key: string]: unknown
}

export interface JobParseRequest {
  readonly path?: string
  readonly text?: string
}

export interface JobRequirementDto {
  readonly text: string
  readonly category?: string
  readonly kind?: string
  readonly line?: number
  readonly [key: string]: unknown
}

export interface InjectionFindingDto {
  readonly line: number
  readonly kind: string
  readonly quote: string
}

export interface JobParseResponse {
  readonly path: string
  readonly title: string
  readonly role: Record<string, unknown>
  readonly requirements: readonly JobRequirementDto[]
  readonly injection: readonly InjectionFindingDto[]
  readonly text_chars: number
  readonly text_preview: string
}

export interface RepoInputDto {
  readonly name: string
  readonly url: string
  readonly path: string
  readonly ref: string
  readonly scope: string | null
}

export interface StartSessionRequest {
  readonly resume: {
    readonly path: string
    readonly pages?: string
    readonly review_path?: string
  }
  readonly job: {
    readonly path: string
  }
  readonly mode: "copilot" | "ai_only"
  readonly repos: readonly RepoInputDto[]
  readonly fetch?: boolean
}

export interface SessionSummaryDto {
  readonly id: string
  readonly created: string
  readonly status: string
  readonly candidate: string
  readonly turns: number
  readonly run_id: string | null
}

export interface SessionsListResponse {
  readonly sessions: readonly SessionSummaryDto[]
}

export interface QuestionSuggestionDto {
  readonly question: string | null
  readonly area?: string
  readonly project?: string
  readonly reason?: string
  readonly why?: string
  readonly evidence?: readonly EvidenceRef[]
  readonly [key: string]: unknown
}

/** Partial response returned by POST /api/session/<sid>/asked */
export interface AskedResponseDto {
  readonly question: string
}

/** Partial response returned by POST /api/session/<sid>/prefetch */
export interface PrefetchResponseDto {
  readonly prefetched?: boolean
  readonly reason?: string
  readonly [key: string]: unknown
}

/** Partial response returned by POST /api/session/<sid>/cancelprefetch */
export interface CancelPrefetchResponseDto {
  readonly cancelled: boolean
}

/** Partial response returned by POST /api/session/<sid>/discard */
export interface DiscardSessionResponseDto {
  readonly discarded: boolean
}

export interface SessionDetailResponse {
  readonly id: string
  readonly created: string
  readonly status: string
  readonly mode: string
  readonly candidate: string
  readonly turns: readonly TurnDto[]
  readonly question: string | null
  readonly suggestion: QuestionSuggestionDto | null
  readonly run_id: string | null
  readonly inputs: Record<string, unknown>
  readonly max_questions: number
  readonly start_seconds: number | null
  readonly brief?: BriefDto
  readonly notes?: Record<string, unknown>
  readonly report?: ReportDto
}

export interface AskedRequest {
  readonly question: string
}

export interface RecordRequest {
  readonly question: string
  readonly answer: string
}

export interface PrefetchRequest {
  readonly answer: string
}

export interface FinishSessionResponse {
  readonly run_id: string
  readonly status: string
  readonly report?: ReportDto
  readonly notes?: Record<string, unknown>
}

export interface RankRequest {
  readonly runs: readonly string[]
  readonly job?: string
}

export interface RankSkillDetailDto {
  readonly level: number | null
  readonly evidence: readonly EvidenceRef[]
}

export interface RankEntryDto {
  readonly run_id: string
  readonly name: string
  readonly verdict: string
  readonly origin: string
  readonly reason: string
  readonly skills: {
    readonly ownership: number | null
    readonly understanding: number | null
    readonly design_reasoning: number | null
  }
  readonly detail: {
    readonly skills: {
      readonly ownership: RankSkillDetailDto
      readonly understanding: RankSkillDetailDto
      readonly design_reasoning: RankSkillDetailDto
    }
    readonly job_fit: readonly JobFitEntryDto[]
    readonly projects: readonly ProjectReportDto[]
  }
}

export interface RankResponse {
  readonly ranking: readonly RankEntryDto[]
}

export interface ApiErrorPayload {
  readonly error: string
  readonly needs_pages?: boolean
  readonly page_count?: number
  readonly [key: string]: unknown
}
