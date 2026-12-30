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
  readonly stt?: { readonly configured: boolean; readonly hint: string }
  readonly face?: { readonly configured: boolean; readonly hint: string }
  readonly integrity_thresholds?: Readonly<Record<string, number>>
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
  readonly practice?: boolean
  readonly integrity?: {
    readonly flagged?: number | null
    readonly notices?: number | null
    readonly avg_question_seconds?: number | null
    readonly tab_switches?: number | null
  }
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
  readonly asked_at?: string | null
  readonly submitted_at?: string | null
  readonly duration_seconds?: number | null
  readonly question_limit_seconds?: number | null
  readonly timed_out?: boolean
  readonly word_count?: number
  readonly char_count?: number
  readonly empty_answer?: boolean
  readonly wpm?: number | null
  readonly typing_seconds?: number | null
  readonly first_keystroke_seconds?: number | null
  readonly idle_seconds?: number | null
  readonly max_idle_seconds?: number | null
  readonly paste_count?: number
  readonly pasted_chars?: number
  readonly max_paste_chars?: number
  readonly copy_count?: number
  readonly edit_count?: number
  readonly delete_count?: number
  readonly clear_count?: number
  readonly pasted_samples?: readonly string[]
  readonly draft_history?: readonly { readonly ms: number; readonly text: string }[]
  readonly large_delete_rewrite?: boolean
  readonly style_shift?: Record<string, unknown> | null
  readonly snapshot?: string | null
  readonly snapshot_faces?: number | null
  readonly speech_text?: string | null
  readonly speech_overlap?: number | null
  readonly audio?: Record<string, unknown> | null
  readonly waiting_seconds?: number | null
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
    readonly practice?: boolean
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
  readonly integrity?: IntegrityDto | null
}

/* ----------------------------------------------------- integrity and media */
export interface InterviewSettingsDto {
  readonly question_limit_seconds?: number
  readonly total_limit_seconds?: number
  readonly level_limits?: Readonly<Record<string, number>>
  readonly area_bonus_seconds?: Readonly<Record<string, number>>
  readonly warn_seconds?: readonly number[]
  readonly extra_time_percent?: number
  readonly allow_pause?: boolean
  readonly allow_extend?: boolean
  readonly allow_break?: boolean
  readonly break_seconds?: number
  readonly camera?: boolean
  readonly stt?: boolean
  readonly link_ttl_hours?: number
  readonly practice?: boolean
}

export interface TimerStateDto {
  readonly now: string
  readonly paused: boolean
  readonly breaks_used: number
  readonly allow_break: boolean
  readonly paused_seconds: number
  readonly extended_seconds: number
  readonly elapsed_seconds: number
  readonly total_limit_seconds: number | null
  readonly total_remaining_seconds: number | null
  readonly question_limit_seconds: number | null
  readonly question_remaining_seconds: number | null
  readonly question_elapsed_seconds: number | null
  readonly warn_seconds: readonly number[]
}

export interface IntegrityFlagReviewDto {
  readonly status: "open" | "acknowledged" | "dismissed" | string
  readonly note?: string
  readonly at?: string
}

export interface IntegrityFlagDto {
  readonly id: string
  readonly kind: string
  readonly severity: "flag" | "notice" | "info" | string
  readonly title: string
  readonly detail: string
  readonly threshold: unknown
  readonly observed: unknown
  readonly time?: string | null
  readonly turn?: number | null
  readonly evidence?: Record<string, unknown>
  readonly review?: IntegrityFlagReviewDto
}

export interface IntegrityQuestionDto {
  readonly turn: number
  readonly question: string
  readonly area?: string
  readonly project?: string
  readonly asked_at?: string | null
  readonly submitted_at?: string | null
  readonly duration_seconds?: number | null
  readonly limit_seconds?: number | null
  readonly timed_out?: boolean
  readonly word_count?: number
  readonly wpm?: number | null
  readonly first_keystroke_seconds?: number | null
  readonly idle_seconds?: number | null
  readonly max_idle_seconds?: number | null
  readonly typing_seconds?: number | null
  readonly paste_count?: number
  readonly pasted_chars?: number
  readonly max_paste_chars?: number
  readonly copy_count?: number
  readonly edit_count?: number
  readonly delete_count?: number
  readonly clear_count?: number
  readonly empty_answer?: boolean
  readonly large_delete_rewrite?: boolean
  readonly style_shift?: Record<string, unknown> | null
  readonly snapshot?: string | null
  readonly snapshot_faces?: number | null
  readonly speech_text?: string | null
  readonly speech_overlap?: number | null
  readonly audio?: Record<string, unknown> | null
  readonly waiting_seconds?: number | null
  readonly tab_switches?: number
  readonly time_away_seconds?: number
  readonly [key: string]: unknown
}

export interface IntegrityTimelineDto {
  readonly at: string
  readonly type: string
  readonly label: string
  readonly turn?: number
  readonly role?: string
  readonly detail?: string
  readonly chars?: number
  readonly limit_seconds?: number
}

export interface IntegrityDto {
  readonly schema?: string
  readonly generated_at?: string
  readonly mode?: string
  readonly practice?: boolean
  readonly rank_policy?: string
  readonly settings?: InterviewSettingsDto
  readonly thresholds?: Readonly<Record<string, number>>
  readonly summary?: Record<string, unknown>
  readonly flags?: readonly IntegrityFlagDto[]
  readonly questions?: readonly IntegrityQuestionDto[]
  readonly timeline?: readonly IntegrityTimelineDto[]
  readonly signals?: Record<string, unknown>
  readonly notes?: readonly string[]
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
  readonly role?: "interviewer" | "viewee"
  readonly repos: readonly RepoInputDto[]
  readonly fetch?: boolean
  readonly settings?: InterviewSettingsDto
  readonly practice?: boolean
}

export interface SessionSummaryDto {
  readonly id: string
  readonly created: string
  readonly status: string
  readonly mode?: string
  readonly candidate: string
  readonly turns: number
  readonly run_id: string | null
  readonly practice?: boolean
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
  readonly bridge?: string | null
  readonly hint?: string | null
  readonly closing?: string | null
  readonly [key: string]: unknown
}

export interface ClarifyRequest {
  readonly kind: "rephrase" | "dont_know"
}

/** Partial response returned by POST /api/session/<sid>/clarify */
export interface ClarifyResponseDto {
  readonly kind: string
  readonly text: string
  readonly question: string
  readonly timer_state?: TimerStateDto
}

/** Partial response returned by POST /api/session/<sid>/asked */
export interface AskedResponseDto {
  readonly question: string
  readonly asked_at?: string
  readonly limit_seconds?: number
  readonly number?: number
  readonly timer_state?: TimerStateDto
}

export interface SessionEventDto {
  readonly seq?: number
  readonly type: string
  readonly received_at: string
  readonly at?: number | string
  readonly role?: string
  readonly source?: string
  readonly detail?: string
  readonly turn?: number
  readonly chars?: number
  readonly limit_seconds?: number
}

export interface SessionEventsResponse {
  readonly events: readonly SessionEventDto[]
  readonly integrity: IntegrityDto
  readonly consent: boolean
}

export interface EventBatchRequest {
  readonly role?: string
  readonly device_id?: string
  readonly device?: {
    readonly ua?: string
    readonly platform?: string
    readonly screen?: string
  }
  readonly events: readonly Partial<SessionEventDto>[]
}

export interface EventBatchResponse {
  readonly ok: boolean
  readonly accepted: number
  readonly warning: string | null
  readonly consent?: boolean
  readonly timer_state?: TimerStateDto
}

export interface TimerControlRequest {
  readonly action: "pause" | "resume" | "extend" | "break"
  readonly role?: string
  readonly seconds?: number
}

export interface TimerControlResponse {
  readonly action: string
  readonly timer_state: TimerStateDto
  readonly breaks_used: number
}

export interface SttRequest {
  readonly audio_base64: string
  readonly mime?: string
}

export interface SttResponse {
  readonly available: boolean
  readonly configured: boolean
  readonly text: string
  readonly error: string
  readonly method: string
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
  readonly role?: string
  readonly roles?: readonly string[]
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
  readonly settings?: InterviewSettingsDto
  readonly practice?: boolean
  readonly timer_state?: TimerStateDto
  readonly consent?: boolean
  readonly token?: string
  readonly token_expires_at?: string
  readonly integrity?: IntegrityDto
}

export interface AskedRequest {
  readonly question: string
}

export interface RecordRequest {
  readonly question: string
  readonly answer: string
  readonly timed_out?: boolean
  readonly typing_seconds?: number
  readonly first_keystroke_seconds?: number
  readonly idle_seconds?: number
  readonly max_idle_seconds?: number
  readonly paste_count?: number
  readonly pasted_chars?: number
  readonly max_paste_chars?: number
  readonly copy_count?: number
  readonly edit_count?: number
  readonly delete_count?: number
  readonly clear_count?: number
  readonly pasted_samples?: readonly string[]
  readonly draft_history?: readonly { readonly ms: number; readonly text: string }[]
  readonly speech_text?: string
  readonly audio?: Record<string, number>
  readonly snapshot_base64?: string
}

export interface PrefetchRequest {
  readonly answer: string
}

export interface FinishSessionResponse {
  readonly run_id: string | null
  readonly status: string
  readonly report?: ReportDto
  readonly notes?: Record<string, unknown>
  readonly practice?: boolean
  readonly integrity?: IntegrityDto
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

export interface FlagReviewRequest {
  readonly flag_id: string
  readonly status: "open" | "acknowledged" | "dismissed"
  readonly note?: string
}

export interface FlagReviewResponse {
  readonly saved: boolean
  readonly flag_id: string
  readonly review: IntegrityFlagReviewDto | null
}

export interface DeleteRunResponse {
  readonly deleted: boolean
  readonly run_id: string
}

export interface ApiErrorPayload {
  readonly error: string
  readonly needs_pages?: boolean
  readonly page_count?: number
  readonly [key: string]: unknown
}
