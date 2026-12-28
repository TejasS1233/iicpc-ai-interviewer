import { useCallback, useEffect, useReducer, useRef } from "react"
import { useNavigate } from "react-router-dom"
import { createInitialInterviewState, transitionInterview } from "../machines/interview"
import {
  useAskedQuestionMutation,
  useCancelPrefetchMutation,
  useDiscardSessionMutation,
  useFinishSessionMutation,
  usePrefetchAnswerMutation,
  useRecordAnswerMutation,
  useSuggestQuestionMutation,
} from "../query/mutations"
import { useSessionDetailQuery } from "../query/queries"
import type { InterviewMachineEvent } from "../types/machines"

function interviewReducer(
  state: ReturnType<typeof createInitialInterviewState>,
  event: InterviewMachineEvent,
) {
  return transitionInterview(state, event).state
}

export function useInterviewController(sessionId: string) {
  const navigate = useNavigate()
  const [state, dispatch] = useReducer(interviewReducer, sessionId, createInitialInterviewState)
  const mountedRef = useRef(true)
  const stateRef = useRef(state)
  const activeQuestionRef = useRef("")

  const sessionQuery = useSessionDetailQuery(sessionId)
  const suggestMutation = useSuggestQuestionMutation(sessionId)
  const askedMutation = useAskedQuestionMutation(sessionId)
  const recordMutation = useRecordAnswerMutation(sessionId)
  const prefetchMutation = usePrefetchAnswerMutation(sessionId)
  const cancelPrefetchMutation = useCancelPrefetchMutation(sessionId)
  const finishMutation = useFinishSessionMutation(sessionId)
  const discardMutation = useDiscardSessionMutation(sessionId)

  useEffect(() => {
    stateRef.current = state
  }, [state])

  useEffect(() => {
    activeQuestionRef.current = sessionQuery.data?.question ?? ""
  }, [sessionQuery.data])

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      dispatch({ type: "NAVIGATE_AWAY" })
    }
  }, [sessionId])

  useEffect(() => {
    if (sessionQuery.data) {
      dispatch({ type: "SYNC_SESSION", session: sessionQuery.data })
    }
  }, [sessionQuery.data])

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

  const record = useCallback(async () => {
    const cur = stateRef.current
    const tid = cur.nextTransitionId
    const check = transitionInterview(cur, { type: "RECORD_BEGIN", transitionId: tid })
    if (!check.accepted) return
    dispatch({ type: "RECORD_BEGIN", transitionId: tid })
    try {
      await recordMutation.mutateAsync({
        question: cur.questionDraft.trim() || activeQuestionRef.current,
        answer: cur.answerDraft.trim(),
      })
      if (!mountedRef.current) return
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
  }, [sessionId, recordMutation])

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
    dispatch({ type: "SET_ANSWER_DRAFT", value })
  }, [])

  const openEndConfirm = useCallback(() => dispatch({ type: "OPEN_END_CONFIRM" }), [])
  const closeEndConfirm = useCallback(() => dispatch({ type: "CLOSE_END_CONFIRM" }), [])
  const dismissError = useCallback(() => dispatch({ type: "DISMISS_ERROR" }), [])

  return {
    state,
    session: sessionQuery.data ?? null,
    isLoading: sessionQuery.isPending,
    loadError:
      sessionQuery.isError && sessionQuery.error instanceof Error
        ? sessionQuery.error.message
        : null,
    retryLoad: () => void sessionQuery.refetch(),
    suggest,
    ask,
    record,
    runPrefetch,
    cancelActivePrefetch,
    finish,
    discard,
    setQuestionDraft,
    setAnswerDraft,
    openEndConfirm,
    closeEndConfirm,
    dismissError,
  }
}
