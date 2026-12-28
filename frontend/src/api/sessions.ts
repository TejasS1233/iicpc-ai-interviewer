import type {
  AskedRequest,
  AskedResponseDto,
  CancelPrefetchResponseDto,
  DiscardSessionResponseDto,
  EvidenceRef,
  EvidenceResponse,
  FinishSessionResponse,
  PrefetchRequest,
  PrefetchResponseDto,
  QuestionSuggestionDto,
  RecordRequest,
  SessionDetailResponse,
  SessionsListResponse,
  TurnDto,
} from "../types/api"
import { getJson, postJson, type RequestOptions } from "./client"
import { buildEvidenceQueryString } from "./runs"

export function fetchSessions(options?: RequestOptions): Promise<SessionsListResponse> {
  return getJson<SessionsListResponse>("/api/sessions", options)
}

export function fetchSessionDetail(
  sessionId: string,
  options?: RequestOptions,
): Promise<SessionDetailResponse> {
  return getJson<SessionDetailResponse>(`/api/session/${encodeURIComponent(sessionId)}`, options)
}

export function fetchSessionEvidence(
  sessionId: string,
  reference: EvidenceRef,
  options?: RequestOptions,
): Promise<EvidenceResponse> {
  const qs = buildEvidenceQueryString(reference)
  return getJson<EvidenceResponse>(
    `/api/session/${encodeURIComponent(sessionId)}/evidence${qs ? `?${qs}` : ""}`,
    options,
  )
}

/** app/ui.py:suggest returns ONLY the suggestion object, not a full SessionDetailResponse. */
export function suggestQuestion(
  sessionId: string,
  options?: RequestOptions,
): Promise<QuestionSuggestionDto> {
  return postJson<QuestionSuggestionDto, Record<string, never>>(
    `/api/session/${encodeURIComponent(sessionId)}/suggest`,
    {},
    options,
  )
}

/** app/ui.py:asked returns ONLY { question: string }, not a full SessionDetailResponse. */
export function markQuestionAsked(
  sessionId: string,
  payload: AskedRequest,
  options?: RequestOptions,
): Promise<AskedResponseDto> {
  return postJson<AskedResponseDto, AskedRequest>(
    `/api/session/${encodeURIComponent(sessionId)}/asked`,
    payload,
    options,
  )
}

/** app/ui.py:record returns ONLY the recorded TurnDto, not a full SessionDetailResponse. */
export function recordAnswer(
  sessionId: string,
  payload: RecordRequest,
  options?: RequestOptions,
): Promise<TurnDto> {
  return postJson<TurnDto, RecordRequest>(
    `/api/session/${encodeURIComponent(sessionId)}/record`,
    payload,
    options,
  )
}

export function prefetchAnswer(
  sessionId: string,
  payload: PrefetchRequest,
  options?: RequestOptions,
): Promise<PrefetchResponseDto> {
  return postJson<PrefetchResponseDto, PrefetchRequest>(
    `/api/session/${encodeURIComponent(sessionId)}/prefetch`,
    payload,
    options,
  )
}

export function cancelPrefetch(
  sessionId: string,
  options?: RequestOptions,
): Promise<CancelPrefetchResponseDto> {
  return postJson<CancelPrefetchResponseDto, Record<string, never>>(
    `/api/session/${encodeURIComponent(sessionId)}/cancelprefetch`,
    {},
    options,
  )
}

export function previewSessionNotes(
  sessionId: string,
  options?: RequestOptions,
): Promise<Record<string, unknown>> {
  return postJson<Record<string, unknown>, Record<string, never>>(
    `/api/session/${encodeURIComponent(sessionId)}/notes`,
    {},
    options,
  )
}

export function finishSession(
  sessionId: string,
  options?: RequestOptions,
): Promise<FinishSessionResponse> {
  return postJson<FinishSessionResponse, Record<string, never>>(
    `/api/session/${encodeURIComponent(sessionId)}/finish`,
    {},
    options,
  )
}

export function discardSession(
  sessionId: string,
  options?: RequestOptions,
): Promise<DiscardSessionResponseDto> {
  return postJson<DiscardSessionResponseDto, Record<string, never>>(
    `/api/session/${encodeURIComponent(sessionId)}/discard`,
    {},
    options,
  )
}
