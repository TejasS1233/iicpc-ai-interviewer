import type {
  JobParseResponse,
  RankResponse,
  ResumeParseResponse,
  SessionDetailResponse,
  FinishSessionResponse,
} from "./api"
import type {
  CitationRequest,
  InputMethodKey,
  OverviewRangeKey,
  ReportTabKey,
  RunsFilterOrigin,
  RunsFilterVerdict,
  SettingsSectionKey,
  SetupDraft,
  SetupStepKey,
  ThemeMode,
} from "./domain"

export type TransitionOutcome<S, E> =
  | { readonly state: S; readonly accepted: true; readonly reason?: undefined }
  | { readonly state: S; readonly accepted: false; readonly reason: string; readonly event: E }

/* ---------------------------------------------------------------- Overview */
export interface OverviewMachineState {
  readonly status: "ready"
  readonly range: OverviewRangeKey
}

export type OverviewMachineEvent = {
  readonly type: "SET_RANGE"
  readonly range: OverviewRangeKey
}

export type OverviewRenderState =
  | { readonly kind: "loading" }
  | { readonly kind: "error"; readonly message: string; readonly retryable: true }
  | { readonly kind: "empty" }
  | { readonly kind: "populated" }

/* ------------------------------------------------------------------- Theme */
export interface ThemeMachineState {
  readonly mode: ThemeMode
}

export type ThemeMachineEvent =
  | { readonly type: "TOGGLE" }
  | { readonly type: "SET"; readonly mode: ThemeMode }

/* --------------------------------------------------------- Command palette */
export type CommandPaletteState =
  | { readonly status: "closed"; readonly query: ""; readonly activeIndex: 0 }
  | { readonly status: "open"; readonly query: string; readonly activeIndex: number }

export type CommandPaletteEvent =
  | { readonly type: "OPEN" }
  | { readonly type: "CLOSE" }
  | { readonly type: "TOGGLE" }
  | { readonly type: "SET_QUERY"; readonly query: string }
  | { readonly type: "MOVE_SELECTION"; readonly delta: number; readonly count: number }
  | { readonly type: "SET_INDEX"; readonly index: number; readonly count: number }

/* ---------------------------------------------------------- Citation modal */
export type CitationModalState =
  | {
      readonly status: "closed"
      readonly request: null
      readonly showContext: true
      readonly showFullDocument: false
    }
  | {
      readonly status: "open"
      readonly request: CitationRequest
      readonly showContext: boolean
      readonly showFullDocument: boolean
    }

export type CitationModalEvent =
  | { readonly type: "OPEN"; readonly request: CitationRequest }
  | { readonly type: "CLOSE" }
  | { readonly type: "TOGGLE_CONTEXT" }
  | { readonly type: "TOGGLE_FULL_DOCUMENT" }

/* -------------------------------------------------------------------- Runs */
export interface RunsFilterState {
  readonly verdict: RunsFilterVerdict
  readonly origin: RunsFilterOrigin
  readonly candidate: string
  readonly query: string
}

export type RunsFilterEvent =
  | { readonly type: "SET_VERDICT"; readonly verdict: RunsFilterVerdict }
  | { readonly type: "SET_ORIGIN"; readonly origin: RunsFilterOrigin }
  | { readonly type: "SET_CANDIDATE"; readonly candidate: string }
  | { readonly type: "SET_QUERY"; readonly query: string }
  | { readonly type: "RESET" }

/* ------------------------------------------------------------------ Report */
export type IntegritySection = "Scoring rules" | "Repositories" | "Methods"
export interface ReportViewState {
  readonly claimId: string | null
  readonly turn: number | null
  readonly section: IntegritySection
  readonly rule: number | null
  readonly activeTab: ReportTabKey
  readonly exportMenuOpen: boolean
}

export type ReportViewEvent =
  | { readonly type: "SELECT_CLAIM"; readonly id: string }
  | { readonly type: "SELECT_TURN"; readonly number: number }
  | { readonly type: "SELECT_SECTION"; readonly section: IntegritySection }
  | { readonly type: "TOGGLE_RULE"; readonly index: number }
  | { readonly type: "SELECT_TAB"; readonly tab: ReportTabKey }
  | { readonly type: "SET_EXPORT_MENU"; readonly open: boolean }

/* ---------------------------------------------------------------- Settings */
export interface SettingsViewState {
  readonly section: SettingsSectionKey
}

export type SettingsViewEvent = {
  readonly type: "SELECT_SECTION"
  readonly section: SettingsSectionKey
}

/* ------------------------------------------------------------------- Setup */
export type SetupAsyncPhase =
  | { readonly kind: "idle" }
  | { readonly kind: "uploading_resume"; readonly transitionId: number }
  | { readonly kind: "parsing_resume"; readonly transitionId: number }
  | { readonly kind: "uploading_job"; readonly transitionId: number }
  | { readonly kind: "parsing_job"; readonly transitionId: number }
  | { readonly kind: "starting_session"; readonly transitionId: number }
  | { readonly kind: "error"; readonly message: string; readonly needsPages?: boolean; readonly pageCount?: number }

export interface RepoDraftForm {
  readonly open: boolean
  readonly method: "path" | "url"
  readonly name: string
  readonly target: string
  readonly ref: string
  readonly scope: string
  readonly editingIndex: number | null
  readonly error: string | null
}

export interface SetupMachineState {
  readonly step: SetupStepKey
  readonly draft: SetupDraft
  readonly repoForm: RepoDraftForm
  readonly parsedResume: ResumeParseResponse | null
  readonly parsedJob: JobParseResponse | null
  readonly phase: SetupAsyncPhase
  readonly requirementView: "summary" | "full"
  readonly advancedOpen: boolean
  readonly resumeDragOver: boolean
  readonly jobDragOver: boolean
  readonly nextTransitionId: number
  readonly startedSessionId: string | null
}

export type SetupMachineEvent =
  | { readonly type: "GO_STEP"; readonly step: SetupStepKey }
  | { readonly type: "UPDATE_DRAFT"; readonly patch: Partial<SetupDraft> }
  | { readonly type: "SET_RESUME_METHOD"; readonly method: InputMethodKey }
  | { readonly type: "SET_JOB_METHOD"; readonly method: InputMethodKey }
  | { readonly type: "RESUME_UPLOAD_BEGIN"; readonly transitionId: number }
  | { readonly type: "RESUME_UPLOAD_SUCCESS"; readonly transitionId: number; readonly path: string }
  | { readonly type: "RESUME_PARSE_BEGIN"; readonly transitionId: number }
  | { readonly type: "RESUME_PARSE_SUCCESS"; readonly transitionId: number; readonly parsed: ResumeParseResponse }
  | { readonly type: "JOB_UPLOAD_BEGIN"; readonly transitionId: number }
  | { readonly type: "JOB_UPLOAD_SUCCESS"; readonly transitionId: number; readonly path: string }
  | { readonly type: "JOB_PARSE_BEGIN"; readonly transitionId: number }
  | { readonly type: "JOB_PARSE_SUCCESS"; readonly transitionId: number; readonly parsed: JobParseResponse }
  | { readonly type: "START_BEGIN"; readonly transitionId: number }
  | { readonly type: "START_SUCCESS"; readonly transitionId: number; readonly sessionId: string }
  | {
      readonly type: "ASYNC_FAILURE"
      readonly transitionId: number
      readonly message: string
      readonly needsPages?: boolean
      readonly pageCount?: number
    }
  | { readonly type: "DISMISS_ERROR" }
  | { readonly type: "TOGGLE_REQUIREMENT_VIEW" }
  | { readonly type: "TOGGLE_ADVANCED" }
  | { readonly type: "SET_RESUME_DRAG"; readonly active: boolean }
  | { readonly type: "SET_JOB_DRAG"; readonly active: boolean }
  | { readonly type: "UPDATE_REPO_FORM"; readonly patch: Partial<RepoDraftForm> }
  | { readonly type: "COMMIT_REPO_FORM" }
  | { readonly type: "EDIT_REPO"; readonly index: number }
  | { readonly type: "CANCEL_REPO_EDIT" }
  | { readonly type: "REMOVE_REPO"; readonly index: number }
  | { readonly type: "CLEAR_RESUME" }
  | { readonly type: "CLEAR_JOB" }
  | { readonly type: "RESET"; readonly initialDraft?: Partial<SetupDraft> }

/* --------------------------------------------------------------- Interview */
export type InterviewPhase =
  | { readonly kind: "brief" }
  | { readonly kind: "suggesting"; readonly transitionId: number }
  | { readonly kind: "question_ready" }
  | { readonly kind: "asking"; readonly transitionId: number }
  | { readonly kind: "answering" }
  | { readonly kind: "recording"; readonly transitionId: number }
  | { readonly kind: "finishing"; readonly transitionId: number }
  | { readonly kind: "finished"; readonly result: FinishSessionResponse }
  | { readonly kind: "discarding"; readonly transitionId: number }
  | { readonly kind: "discarded" }

export type PrefetchPhase =
  | { readonly kind: "idle" }
  | { readonly kind: "running"; readonly transitionId: number; readonly answerSnapshot: string }
  | { readonly kind: "completed"; readonly transitionId: number; readonly answerSnapshot: string }
  | { readonly kind: "cancelled" }
  | { readonly kind: "failed"; readonly message: string }

export interface InterviewMachineState {
  readonly sessionId: string
  readonly phase: InterviewPhase
  readonly questionDraft: string
  readonly answerDraft: string
  readonly answerRevision: number
  readonly prefetch: PrefetchPhase
  readonly endConfirmOpen: boolean
  readonly errorMessage: string | null
  readonly nextTransitionId: number
  readonly activeSessionId: string
}

export type InterviewMachineEvent =
  | { readonly type: "SYNC_SESSION"; readonly session: SessionDetailResponse }
  | { readonly type: "NAVIGATE_AWAY" }
  | { readonly type: "SET_QUESTION_DRAFT"; readonly value: string }
  | { readonly type: "SET_ANSWER_DRAFT"; readonly value: string }
  | { readonly type: "SUGGEST_BEGIN"; readonly transitionId: number }
  | {
      readonly type: "SUGGEST_SUCCESS"
      readonly transitionId: number
      readonly sessionId: string
      readonly question: string
      readonly reason?: string
    }
  | { readonly type: "ASK_BEGIN"; readonly transitionId: number }
  | { readonly type: "ASK_SUCCESS"; readonly transitionId: number; readonly sessionId: string }
  | { readonly type: "RECORD_BEGIN"; readonly transitionId: number; readonly allowEmpty?: boolean }
  | { readonly type: "RECORD_SUCCESS"; readonly transitionId: number; readonly sessionId: string }
  | { readonly type: "PREFETCH_BEGIN"; readonly transitionId: number; readonly answerSnapshot: string }
  | { readonly type: "PREFETCH_SUCCESS"; readonly transitionId: number; readonly sessionId: string; readonly answerSnapshot: string }
  | { readonly type: "PREFETCH_FAILURE"; readonly transitionId: number; readonly sessionId: string; readonly message: string }
  | { readonly type: "PREFETCH_CANCEL" }
  | { readonly type: "OPEN_END_CONFIRM" }
  | { readonly type: "CLOSE_END_CONFIRM" }
  | { readonly type: "FINISH_BEGIN"; readonly transitionId: number }
  | { readonly type: "FINISH_SUCCESS"; readonly transitionId: number; readonly sessionId: string; readonly result: FinishSessionResponse }
  | { readonly type: "DISCARD_BEGIN"; readonly transitionId: number }
  | { readonly type: "DISCARD_SUCCESS"; readonly transitionId: number; readonly sessionId: string }
  | { readonly type: "ASYNC_FAILURE"; readonly transitionId: number; readonly sessionId: string; readonly message: string }
  | { readonly type: "DISMISS_ERROR" }

/* ----------------------------------------------------------------- Compare */
export type ComparePhase =
  | { readonly kind: "selecting" }
  | { readonly kind: "ranking"; readonly transitionId: number }
  | { readonly kind: "ranked"; readonly result: RankResponse }
  | { readonly kind: "error"; readonly message: string }

export interface CompareMachineState {
  readonly selectedIds: readonly string[]
  readonly phase: ComparePhase
  readonly howRankingWorksOpen: boolean
  readonly activeDetailRunId: string | null
  readonly nextTransitionId: number
}

export type CompareMachineEvent =
  | { readonly type: "TOGGLE_RUN"; readonly runId: string }
  | { readonly type: "SELECT_ALL"; readonly runIds: readonly string[] }
  | { readonly type: "CLEAR" }
  | { readonly type: "RANK_BEGIN"; readonly transitionId: number }
  | { readonly type: "RANK_SUCCESS"; readonly transitionId: number; readonly result: RankResponse }
  | { readonly type: "RANK_FAILURE"; readonly transitionId: number; readonly message: string }
  | { readonly type: "RESET_RESULT" }
  | { readonly type: "SET_HELP_OPEN"; readonly open: boolean }
  | { readonly type: "SET_DETAIL_RUN"; readonly runId: string | null }
