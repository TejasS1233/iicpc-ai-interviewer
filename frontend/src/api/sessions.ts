import type {
  AskedRequest,
  AskedResponseDto,
  CancelPrefetchResponseDto,
  ClarifyRequest,
  ClarifyResponseDto,
  DiscardSessionResponseDto,
  EventBatchRequest,
  EventBatchResponse,
  EvidenceRef,
  EvidenceResponse,
  FinishSessionResponse,
  PrefetchRequest,
  PrefetchResponseDto,
  QuestionSuggestionDto,
  RecordRequest,
  SessionDetailResponse,
  SessionEventsResponse,
  SessionsListResponse,
  SttRequest,
  SttResponse,
  TimerControlRequest,
  TimerControlResponse,
  TurnDto,
} from "../types/api"
import { getJson, postJson, type RequestOptions } from "./client"
import { buildEvidenceQueryString } from "./runs"

const TOKEN_KEY = "evident.session.tokens"

function tokenMap(): Record<string, string> {
  try {
    const raw = window.localStorage.getItem(TOKEN_KEY)
    const parsed = raw ? (JSON.parse(raw) as unknown) : {}
    return parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? (parsed as Record<string, string>)
      : {}
  } catch {
    return {}
  }
}

export function rememberSessionToken(sessionId: string, token: string): void {
  if (!sessionId || !token) return
  try {
    const map = tokenMap()
    map[sessionId] = token
    window.localStorage.setItem(TOKEN_KEY, JSON.stringify(map))
  } catch {
    // Local storage can be off; the hash token still works in this tab.
  }
}

/** The signed session token from the hash link or from local storage. */
export function sessionToken(sessionId: string): string {
  try {
    const hash = window.location.hash || ""
    const queryAt = hash.indexOf("?")
    if (queryAt >= 0) {
      const path = hash.slice(0, queryAt)
      const interviewAt = path.indexOf("/interview/")
      if (interviewAt >= 0) {
        const rawId = path.slice(interviewAt + "/interview/".length).replace(/\/+$/, "")
        let hashSessionId = rawId
        try {
          hashSessionId = decodeURIComponent(rawId)
        } catch {
          hashSessionId = rawId
        }
        // A stale hash link for another session must not lend its token.
        if (hashSessionId && hashSessionId !== sessionId) {
          return tokenMap()[sessionId] ?? ""
        }
      }
      const token = new URLSearchParams(hash.slice(queryAt + 1)).get("token")
      if (token) {
        rememberSessionToken(sessionId, token)
        return token
      }
    }
  } catch {
    // Ignore malformed URLs.
  }
  return tokenMap()[sessionId] ?? ""
}

function auth(sessionId: string, options?: RequestOptions): RequestOptions {
  const token = sessionToken(sessionId)
  return {
    ...options,
    headers: {
      ...(options?.headers ?? {}),
      ...(token ? { "X-Session-Token": token } : {}),
    },
  }
}

function sessionPath(sessionId: string, action = ""): string {
  return `/api/session/${encodeURIComponent(sessionId)}${action ? `/${action}` : ""}`
}

export function fetchSessions(options?: RequestOptions): Promise<SessionsListResponse> {
  return getJson<SessionsListResponse>("/api/sessions", options)
}

export function fetchSessionDetail(
  sessionId: string,
  options?: RequestOptions,
): Promise<SessionDetailResponse> {
  return getJson<SessionDetailResponse>(sessionPath(sessionId), auth(sessionId, options))
}

export function fetchSessionEvidence(
  sessionId: string,
  reference: EvidenceRef,
  options?: RequestOptions,
): Promise<EvidenceResponse> {
  const qs = buildEvidenceQueryString(reference)
  return getJson<EvidenceResponse>(
    `${sessionPath(sessionId, "evidence")}${qs ? `?${qs}` : ""}`,
    auth(sessionId, options),
  )
}

export function fetchSessionEvents(
  sessionId: string,
  options?: RequestOptions,
): Promise<SessionEventsResponse> {
  return getJson<SessionEventsResponse>(sessionPath(sessionId, "events"), auth(sessionId, options))
}

/** app/ui.py:suggest returns ONLY the suggestion object, not a full SessionDetailResponse. */
export function suggestQuestion(
  sessionId: string,
  options?: RequestOptions,
): Promise<QuestionSuggestionDto> {
  return postJson<QuestionSuggestionDto, Record<string, never>>(
    sessionPath(sessionId, "suggest"),
    {},
    auth(sessionId, options),
  )
}

/** app/ui.py:asked returns ONLY { question: string }, not a full SessionDetailResponse. */
export function markQuestionAsked(
  sessionId: string,
  payload: AskedRequest,
  options?: RequestOptions,
): Promise<AskedResponseDto> {
  return postJson<AskedResponseDto, AskedRequest>(
    sessionPath(sessionId, "asked"),
    payload,
    auth(sessionId, options),
  )
}

/** app/ui.py:clarify returns { kind, text, question, timer_state } for the current question. */
export function clarifyQuestion(
  sessionId: string,
  payload: ClarifyRequest,
  options?: RequestOptions,
): Promise<ClarifyResponseDto> {
  return postJson<ClarifyResponseDto, ClarifyRequest>(
    sessionPath(sessionId, "clarify"),
    payload,
    auth(sessionId, options),
  )
}

/** app/ui.py:record returns ONLY the recorded TurnDto, not a full SessionDetailResponse. */
export function recordAnswer(
  sessionId: string,
  payload: RecordRequest,
  options?: RequestOptions,
): Promise<TurnDto> {
  return postJson<TurnDto, RecordRequest>(
    sessionPath(sessionId, "record"),
    payload,
    auth(sessionId, options),
  )
}

export function prefetchAnswer(
  sessionId: string,
  payload: PrefetchRequest,
  options?: RequestOptions,
): Promise<PrefetchResponseDto> {
  return postJson<PrefetchResponseDto, PrefetchRequest>(
    sessionPath(sessionId, "prefetch"),
    payload,
    auth(sessionId, options),
  )
}

export function cancelPrefetch(
  sessionId: string,
  options?: RequestOptions,
): Promise<CancelPrefetchResponseDto> {
  return postJson<CancelPrefetchResponseDto, Record<string, never>>(
    sessionPath(sessionId, "cancelprefetch"),
    {},
    auth(sessionId, options),
  )
}

export function previewSessionNotes(
  sessionId: string,
  options?: RequestOptions,
): Promise<Record<string, unknown>> {
  return postJson<Record<string, unknown>, Record<string, never>>(
    sessionPath(sessionId, "notes"),
    {},
    auth(sessionId, options),
  )
}

export function finishSession(
  sessionId: string,
  options?: RequestOptions,
): Promise<FinishSessionResponse> {
  return postJson<FinishSessionResponse, Record<string, never>>(
    sessionPath(sessionId, "finish"),
    {},
    auth(sessionId, options),
  )
}

export function discardSession(
  sessionId: string,
  options?: RequestOptions,
): Promise<DiscardSessionResponseDto> {
  return postJson<DiscardSessionResponseDto, Record<string, never>>(
    sessionPath(sessionId, "discard"),
    {},
    auth(sessionId, options),
  )
}

export function sendSessionEvents(
  sessionId: string,
  payload: EventBatchRequest,
  options?: RequestOptions,
): Promise<EventBatchResponse> {
  return postJson<EventBatchResponse, EventBatchRequest>(
    sessionPath(sessionId, "event"),
    payload,
    auth(sessionId, options),
  )
}

export function controlTimer(
  sessionId: string,
  payload: TimerControlRequest,
  options?: RequestOptions,
): Promise<TimerControlResponse> {
  return postJson<TimerControlResponse, TimerControlRequest>(
    sessionPath(sessionId, "timer"),
    payload,
    auth(sessionId, options),
  )
}

export function transcribeAudio(
  sessionId: string,
  payload: SttRequest,
  options?: RequestOptions,
): Promise<SttResponse> {
  return postJson<SttResponse, SttRequest>(
    sessionPath(sessionId, "stt"),
    payload,
    auth(sessionId, options),
  )
}
