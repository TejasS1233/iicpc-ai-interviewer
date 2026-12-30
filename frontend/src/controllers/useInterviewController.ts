import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react"
import { useNavigate, useSearchParams } from "react-router-dom"
import { createInitialInterviewState, transitionInterview } from "../machines/interview"
import { resolveInterviewRole } from "../lib/interview-roles"
import { InterviewTelemetry } from "../lib/telemetry"
import type { MediaSubmitExtra } from "./useInterviewMedia"
import { sessionToken } from "../api/sessions"
import {
  useAskedQuestionMutation,
  useCancelPrefetchMutation,
  useClarifyMutation,
  useDiscardSessionMutation,
  useFinishSessionMutation,
  usePrefetchAnswerMutation,
  useRecordAnswerMutation,
  useSuggestQuestionMutation,
  useTimerControlMutation,
  useTranscribeMutation,
} from "../query/mutations"
import { useMetaQuery, useSessionDetailQuery } from "../query/queries"
import type { InterviewMachineEvent } from "../types/machines"
import type { SttRequest, TimerControlRequest, TimerStateDto } from "../types/api"

function interviewReducer(
  state: ReturnType<typeof createInitialInterviewState>,
  event: InterviewMachineEvent,
) {
  return transitionInterview(state, event).state
}

function draftKey(sessionId: string, number: number): string {
  return `evident.draft.${sessionId}.${number}`
}

export function useInterviewController(sessionId: string) {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [state, dispatch] = useReducer(interviewReducer, sessionId, createInitialInterviewState)
  const mountedRef = useRef(true)
  const stateRef = useRef(state)
  const activeQuestionRef = useRef("")
  const autoTurnRef = useRef<number | null>(null)
  const trackedQuestionRef = useRef("")
  const joinedRef = useRef("")
  const handledTimeoutRef = useRef("")
  const handledTotalRef = useRef(false)
  const telemetryRef = useRef<InterviewTelemetry | null>(null)

  const [notice, setNotice] = useState<string | null>(null)
  const [consentLocal, setConsentLocal] = useState(false)
  const [nowMs, setNowMs] = useState(() => Date.now())
  const [clarification, setClarification] = useState<{ questionKey: string; text: string } | null>(
    null,
  )

  const sessionQuery = useSessionDetailQuery(sessionId)
  const metaQuery = useMetaQuery()
  const suggestMutation = useSuggestQuestionMutation(sessionId)
  const askedMutation = useAskedQuestionMutation(sessionId)
  const recordMutation = useRecordAnswerMutation(sessionId)
  const prefetchMutation = usePrefetchAnswerMutation(sessionId)
  const cancelPrefetchMutation = useCancelPrefetchMutation(sessionId)
  const finishMutation = useFinishSessionMutation(sessionId)
  const discardMutation = useDiscardSessionMutation(sessionId)
  const timerMutation = useTimerControlMutation(sessionId)
  const transcribeMutation = useTranscribeMutation(sessionId)
  const clarifyMutation = useClarifyMutation(sessionId)

  const session = sessionQuery.data ?? null
  const mode = session?.mode ?? "copilot"
  const role = session
    ? resolveInterviewRole(mode, searchParams.get("role"), session.role)
    : "interviewer"
  const status = session?.status ?? ""
  const sessionQuestion = session?.question ?? ""
  const turnCount = session?.turns.length ?? 0
  const consentAck = consentLocal || Boolean(session?.consent)
  const clarifying = clarifyMutation.isPending
  // A clarification belongs to the question it was asked for; when the question
  // changes (or the turn advances) it is derived away without extra state churn.
  const clarificationText =
    clarification && clarification.questionKey === sessionQuestion ? clarification.text : null

  useEffect(() => {
    stateRef.current = state
  }, [state])

  useEffect(() => {
    activeQuestionRef.current = sessionQuestion
  }, [sessionQuestion])

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      dispatch({ type: "NAVIGATE_AWAY" })
    }
  }, [sessionId])

  useEffect(() => {
    const telemetry = new InterviewTelemetry({
      sessionId,
      role: "",
      onNotice: (message) => setNotice(message),
      onTimerSync: () => {
        void sessionQuery.refetch()
      },
    })
    telemetry.attach()
    telemetryRef.current = telemetry
    return () => {
      telemetry.dispose()
      telemetryRef.current = null
    }
    // The telemetry object lives for the whole session page.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId])

  useEffect(() => {
    telemetryRef.current?.setRole(role)
  }, [role])

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [])

  useEffect(() => {
    if (sessionQuery.data) {
      dispatch({ type: "SYNC_SESSION", session: sessionQuery.data })
    }
  }, [sessionQuery.data])

  useEffect(() => {
    if (!session) return
    if (joinedRef.current === sessionId) return
    joinedRef.current = sessionId
    const source = searchParams.get("role") ? "url" : "default"
    telemetryRef.current?.joined(source)
  }, [session, sessionId, searchParams])

  // Start the per-question capture and restore a saved draft after a reload.
  useEffect(() => {
    if (!sessionQuestion || !session) return
    const number = session.turns.length + 1
    const key = `${number}:${sessionQuestion}`
    if (trackedQuestionRef.current === key) return
    trackedQuestionRef.current = key
    telemetryRef.current?.startQuestion(number, sessionQuestion)
    try {
      const saved = window.localStorage.getItem(draftKey(sessionId, number))
      if (saved && saved.trim() && !stateRef.current.answerDraft.trim()) {
        dispatch({ type: "SET_ANSWER_DRAFT", value: saved })
      }
    } catch {
      // Local storage can be off; the draft just is not restored.
    }
  }, [session, sessionQuestion, sessionId])

  // Autosave the answer draft so a reload does not lose it.
  useEffect(() => {
    if (!sessionQuestion || !session) return
    const number = session.turns.length + 1
    try {
      if (state.answerDraft) {
        window.localStorage.setItem(draftKey(sessionId, number), state.answerDraft)
      } else {
        window.localStorage.removeItem(draftKey(sessionId, number))
      }
    } catch {
      // Autosave is best-effort.
    }
  }, [state.answerDraft, sessionQuestion, session, sessionId])

  const timerState: TimerStateDto | null = session?.timer_state ?? null
  const timerFetchedAt = sessionQuery.dataUpdatedAt
  const timerView = useMemo(() => {
    if (!timerState) return null
    const extra = timerState.paused ? 0 : Math.max(0, (nowMs - timerFetchedAt) / 1000)
    return {
      ...timerState,
      questionRemaining:
        timerState.question_remaining_seconds === null
          ? null
          : Math.max(0, timerState.question_remaining_seconds - extra),
      totalRemaining:
        timerState.total_remaining_seconds === null
          ? null
          : Math.max(0, timerState.total_remaining_seconds - extra),
      elapsed: timerState.elapsed_seconds + extra,
    }
  }, [timerState, timerFetchedAt, nowMs])

  const dismissNotice = useCallback(() => setNotice(null), [])

  const giveConsent = useCallback(() => {
    setConsentLocal(true)
    telemetryRef.current?.consent()
    void sessionQuery.refetch()
  }, [sessionQuery])

  const suggest = useCallback(async () => {
    const data = sessionQuery.data
    if (data && data.turns.length >= (data.max_questions || 10)) {
      return
    }
    const cur = stateRef.current
    const tid = cur.nextTransitionId
    const check = transitionInterview(cur, { type: "SUGGEST_BEGIN", transitionId: tid })
    if (!check.accepted) return
    dispatch({ type: "SUGGEST_BEGIN", transitionId: tid })
    try {
      const suggestion = await suggestMutation.mutateAsync()
      if (!mountedRef.current) return
      dispatch({
        type: "SUGGEST_SUCCESS",
        transitionId: tid,
        sessionId,
        question: suggestion.question ?? "",
        reason: suggestion.reason ?? suggestion.why,
      })
    } catch (err) {
      if (!mountedRef.current) return
      dispatch({
        type: "ASYNC_FAILURE",
        transitionId: tid,
        sessionId,
        message: err instanceof Error ? err.message : "Failed to suggest a question",
      })
    }
  }, [sessionId, sessionQuery.data, suggestMutation])

  const ask = useCallback(async () => {
    const cur = stateRef.current
    const tid = cur.nextTransitionId
    const check = transitionInterview(cur, { type: "ASK_BEGIN", transitionId: tid })
    if (!check.accepted) return
    dispatch({ type: "ASK_BEGIN", transitionId: tid })
    try {
      await askedMutation.mutateAsync({ question: cur.questionDraft.trim() })
      if (!mountedRef.current) return
      dispatch({ type: "ASK_SUCCESS", transitionId: tid, sessionId })
    } catch (err) {
      if (!mountedRef.current) return
      dispatch({
        type: "ASYNC_FAILURE",
        transitionId: tid,
        sessionId,
        message: err instanceof Error ? err.message : "Failed to mark question asked",
      })
    }
  }, [sessionId, askedMutation])

  const clarify = useCallback(
    async (kind: "rephrase" | "dont_know") => {
      const data = sessionQuery.data
      if (!data || data.status === "finished") return
      const questionKey = data.question ?? ""
      try {
        const response = await clarifyMutation.mutateAsync({ kind })
        if (!mountedRef.current) return
        setClarification({ questionKey, text: response.text })
        await sessionQuery.refetch()
      } catch (err) {
        if (!mountedRef.current) return
        setNotice(err instanceof Error ? err.message : "Failed to clarify question")
      }
    },
    [clarifyMutation, sessionQuery],
  )

  const clearClarification = useCallback(() => setClarification(null), [])

  // In AI-only mode the AI acts as the interviewer: fetch one question and ask it
  // automatically, once for each recorded turn.
  useEffect(() => {
    const data = sessionQuery.data
    if (!data || data.mode !== "ai_only" || data.status === "finished") return
    if (data.turns.length >= (data.max_questions || 10)) return
    if (data.question) return
    if (state.phase.kind !== "brief" || state.errorMessage) return
    if (autoTurnRef.current === data.turns.length) return
    autoTurnRef.current = data.turns.length
    void suggest()
  }, [sessionQuery.data, state.phase.kind, state.errorMessage, suggest])

  useEffect(() => {
    const data = sessionQuery.data
    if (!data || data.mode !== "ai_only" || data.status === "finished") return
    if (state.phase.kind !== "question_ready" || !state.questionDraft.trim()) return
    void ask()
  }, [sessionQuery.data, state.phase.kind, state.questionDraft, ask])

  const record = useCallback(
    async (extra?: MediaSubmitExtra, opts?: { timedOut?: boolean }) => {
      const cur = stateRef.current
      const tid = cur.nextTransitionId
      const timedOut = Boolean(opts?.timedOut)
      const check = transitionInterview(cur, {
        type: "RECORD_BEGIN",
        transitionId: tid,
        allowEmpty: timedOut,
      })
      if (!check.accepted) return
      dispatch({ type: "RECORD_BEGIN", transitionId: tid, allowEmpty: timedOut })
      try {
        const metrics = telemetryRef.current?.snapshotForSubmit()
        const typed = cur.answerDraft.trim()
        const answer = timedOut && !typed ? "" : typed
        const number = turnCount + 1
        await recordMutation.mutateAsync({
          question: cur.questionDraft.trim() || activeQuestionRef.current,
          answer,
          ...metrics,
          ...(timedOut ? { timed_out: true } : {}),
          ...(extra?.speech_text ? { speech_text: extra.speech_text } : {}),
          ...(extra?.audio ? { audio: extra.audio } : {}),
          ...(extra?.snapshot_base64 ? { snapshot_base64: extra.snapshot_base64 } : {}),
        })
        if (!mountedRef.current) return
        telemetryRef.current?.endQuestion()
        telemetryRef.current?.takeSpeechText()
        try {
          window.localStorage.removeItem(draftKey(sessionId, number))
        } catch {
          // Ignore storage errors.
        }
        dispatch({ type: "RECORD_SUCCESS", transitionId: tid, sessionId })
      } catch (err) {
        if (!mountedRef.current) return
        dispatch({
          type: "ASYNC_FAILURE",
          transitionId: tid,
          sessionId,
          message: err instanceof Error ? err.message : "Failed to record answer",
        })
      }
    },
    [sessionId, recordMutation, turnCount],
  )

  const finish = useCallback(async () => {
    const cur = stateRef.current
    const tid = cur.nextTransitionId
    const check = transitionInterview(cur, { type: "FINISH_BEGIN", transitionId: tid })
    if (!check.accepted) return
    dispatch({ type: "FINISH_BEGIN", transitionId: tid })
    try {
      const result = await finishMutation.mutateAsync()
      if (!mountedRef.current) return
      dispatch({ type: "FINISH_SUCCESS", transitionId: tid, sessionId, result })
    } catch (err) {
      if (!mountedRef.current) return
      dispatch({
        type: "ASYNC_FAILURE",
        transitionId: tid,
        sessionId,
        message: err instanceof Error ? err.message : "Failed to finish interview",
      })
    }
  }, [sessionId, finishMutation])

  // Per-question timeout: the viewee turn auto-submits as timed out.
  // In AI-only mode an empty answer records "no answer" and the AI moves on.
  useEffect(() => {
    const data = sessionQuery.data
    if (!data || data.status === "finished" || !data.question) return
    if (role !== "viewee") return
    if (state.phase.kind !== "answering") return
    const remaining = timerView?.questionRemaining
    if (remaining === null || remaining === undefined || remaining > 0) return
    const key = `${data.turns.length}:${data.question}`
    if (handledTimeoutRef.current === key) return
    handledTimeoutRef.current = key
    void record(undefined, { timedOut: true })
  }, [sessionQuery.data, state.phase.kind, timerView, role, record])

  // AI-only total timer: stop the interview when the total time ends.
  useEffect(() => {
    if (mode !== "ai_only" || status === "finished" || role !== "viewee") return
    const total = timerView?.totalRemaining
    if (total === null || total === undefined || total > 0) return
    if (handledTotalRef.current) return
    if (state.phase.kind === "finishing" || state.phase.kind === "finished") return
    handledTotalRef.current = true
    telemetryRef.current?.event("total_time_up", { role })
    void finish()
  }, [mode, status, role, timerView, state.phase.kind, finish])

  const runPrefetch = useCallback(async () => {
    const cur = stateRef.current
    const snapshot = cur.answerDraft.trim()
    if (!snapshot) return
    const tid = cur.nextTransitionId
    const check = transitionInterview(cur, {
      type: "PREFETCH_BEGIN",
      transitionId: tid,
      answerSnapshot: snapshot,
    })
    if (!check.accepted) return
    dispatch({ type: "PREFETCH_BEGIN", transitionId: tid, answerSnapshot: snapshot })
    try {
      await prefetchMutation.mutateAsync({ answer: snapshot })
      if (!mountedRef.current) return
      dispatch({
        type: "PREFETCH_SUCCESS",
        transitionId: tid,
        sessionId,
        answerSnapshot: snapshot,
      })
    } catch (err) {
      if (!mountedRef.current) return
      dispatch({
        type: "PREFETCH_FAILURE",
        transitionId: tid,
        sessionId,
        message: err instanceof Error ? err.message : "Prefetch failed",
      })
    }
  }, [sessionId, prefetchMutation])

  const cancelActivePrefetch = useCallback(async () => {
    dispatch({ type: "PREFETCH_CANCEL" })
    try {
      await cancelPrefetchMutation.mutateAsync()
    } catch {
      // cancel is best-effort
    }
  }, [cancelPrefetchMutation])

  const discard = useCallback(async () => {
    const cur = stateRef.current
    const tid = cur.nextTransitionId
    const check = transitionInterview(cur, { type: "DISCARD_BEGIN", transitionId: tid })
    if (!check.accepted) return
    dispatch({ type: "DISCARD_BEGIN", transitionId: tid })
    try {
      await discardMutation.mutateAsync()
      if (!mountedRef.current) return
      dispatch({ type: "DISCARD_SUCCESS", transitionId: tid, sessionId })
      navigate("/runs")
    } catch (err) {
      if (!mountedRef.current) return
      dispatch({
        type: "ASYNC_FAILURE",
        transitionId: tid,
        sessionId,
        message: err instanceof Error ? err.message : "Failed to discard interview",
      })
    }
  }, [sessionId, discardMutation, navigate])

  const setQuestionDraft = useCallback((value: string) => {
    dispatch({ type: "SET_QUESTION_DRAFT", value })
  }, [])

  const setAnswerDraft = useCallback((value: string) => {
    telemetryRef.current?.noteInput(stateRef.current.answerDraft, value)
    dispatch({ type: "SET_ANSWER_DRAFT", value })
  }, [])

  const answerKeyDown = useCallback((key: string) => {
    telemetryRef.current?.noteKey(key)
  }, [])

  const answerPaste = useCallback((text: string) => {
    telemetryRef.current?.notePaste(text)
  }, [])

  const answerCopy = useCallback(() => {
    telemetryRef.current?.noteCopy()
  }, [])

  const noteEvent = useCallback((type: string, extra?: Record<string, unknown>) => {
    telemetryRef.current?.event(type, extra)
  }, [])

  const runTimer = useCallback(
    async (payload: TimerControlRequest) => {
      try {
        await timerMutation.mutateAsync(payload)
        await sessionQuery.refetch()
      } catch (err) {
        setNotice(err instanceof Error ? err.message : "Timer action failed")
      }
    },
    [timerMutation, sessionQuery],
  )

  const pauseTimer = useCallback(() => void runTimer({ action: "pause", role: "interviewer" }), [runTimer])
  const resumeTimer = useCallback(() => void runTimer({ action: "resume", role: "interviewer" }), [runTimer])
  const extendTimer = useCallback(
    (seconds = 60) => void runTimer({ action: "extend", role: "interviewer", seconds }),
    [runTimer],
  )
  const takeBreak = useCallback(() => void runTimer({ action: "break", role: "viewee" }), [runTimer])

  const transcribe = useCallback(
    (payload: SttRequest) => transcribeMutation.mutateAsync(payload),
    [transcribeMutation],
  )

  const openEndConfirm = useCallback(() => dispatch({ type: "OPEN_END_CONFIRM" }), [])
  const closeEndConfirm = useCallback(() => dispatch({ type: "CLOSE_END_CONFIRM" }), [])
  const dismissError = useCallback(() => dispatch({ type: "DISMISS_ERROR" }), [])

  return {
    state,
    session,
    role,
    token: session?.token || sessionToken(sessionId),
    sttStatus: metaQuery.data?.stt ?? null,
    settings: session?.settings ?? null,
    practice: Boolean(session?.practice),
    timerView,
    notice,
    dismissNotice,
    consentAck,
    giveConsent,
    isLoading: sessionQuery.isPending,
    loadError:
      sessionQuery.isError && sessionQuery.error instanceof Error
        ? sessionQuery.error.message
        : null,
    retryLoad: () => void sessionQuery.refetch(),
    refresh: () => void sessionQuery.refetch(),
    suggest,
    ask,
    clarify,
    clarifying,
    clarificationText,
    clearClarification,
    record,
    runPrefetch,
    cancelActivePrefetch,
    finish,
    discard,
    setQuestionDraft,
    setAnswerDraft,
    answerKeyDown,
    answerPaste,
    answerCopy,
    noteEvent,
    pauseTimer,
    resumeTimer,
    extendTimer,
    takeBreak,
    transcribe,
    openEndConfirm,
    closeEndConfirm,
    dismissError,
  }
}
