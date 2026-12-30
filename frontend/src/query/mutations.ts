import { useMutation, useQueryClient } from "@tanstack/react-query"
import { rankRuns } from "../api/rank"
import { deleteRun, reviewRunFlag } from "../api/runs"
import { parseJob, parseResume, startSession, uploadFile } from "../api/setup"
import {
  cancelPrefetch,
  clarifyQuestion,
  controlTimer,
  discardSession,
  finishSession,
  markQuestionAsked,
  prefetchAnswer,
  previewSessionNotes,
  recordAnswer,
  suggestQuestion,
  transcribeAudio,
} from "../api/sessions"
import type {
  AskedRequest,
  ClarifyRequest,
  FlagReviewRequest,
  JobParseRequest,
  PrefetchRequest,
  RankRequest,
  RecordRequest,
  ResumeParseRequest,
  StartSessionRequest,
  SttRequest,
  TimerControlRequest,
  UploadRequest,
} from "../types/api"
import { metaKeys, runsKeys, sessionsKeys } from "./keys"
import {
  applyAskedToSession,
  applyFinishedToSession,
  applyRecordedTurnToSession,
  applySuggestionToSession,
} from "./session-cache"

export function useUploadFileMutation() {
  return useMutation({
    mutationFn: (payload: UploadRequest) => uploadFile(payload),
    retry: 0,
  })
}

export function useParseResumeMutation() {
  return useMutation({
    mutationFn: (payload: ResumeParseRequest) => parseResume(payload),
    retry: 0,
  })
}

export function useParseJobMutation() {
  return useMutation({
    mutationFn: (payload: JobParseRequest) => parseJob(payload),
    retry: 0,
  })
}

export function useStartSessionMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: StartSessionRequest) => startSession(payload),
    retry: 0,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: sessionsKeys.lists() })
      void queryClient.invalidateQueries({ queryKey: metaKeys.cache() })
    },
  })
}

export function useSuggestQuestionMutation(sessionId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => suggestQuestion(sessionId),
    retry: 0,
    onSuccess: (suggestion) => {
      queryClient.setQueryData(sessionsKeys.detail(sessionId), (prev: Parameters<typeof applySuggestionToSession>[0]) =>
        applySuggestionToSession(prev, suggestion),
      )
      void queryClient.invalidateQueries({ queryKey: sessionsKeys.detail(sessionId) })
    },
  })
}

export function useAskedQuestionMutation(sessionId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: AskedRequest) => markQuestionAsked(sessionId, payload),
    retry: 0,
    onSuccess: (asked) => {
      queryClient.setQueryData(sessionsKeys.detail(sessionId), (prev: Parameters<typeof applyAskedToSession>[0]) =>
        applyAskedToSession(prev, asked),
      )
      void queryClient.invalidateQueries({ queryKey: sessionsKeys.detail(sessionId) })
    },
  })
}

export function useClarifyMutation(sessionId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: ClarifyRequest) => clarifyQuestion(sessionId, payload),
    retry: 0,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: sessionsKeys.detail(sessionId) })
    },
  })
}

export function useRecordAnswerMutation(sessionId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: RecordRequest) => recordAnswer(sessionId, payload),
    retry: 0,
    onSuccess: (turn) => {
      queryClient.setQueryData(
        sessionsKeys.detail(sessionId),
        (prev: Parameters<typeof applyRecordedTurnToSession>[0]) =>
          applyRecordedTurnToSession(prev, turn),
      )
      void queryClient.invalidateQueries({ queryKey: sessionsKeys.detail(sessionId) })
      void queryClient.invalidateQueries({ queryKey: sessionsKeys.lists() })
    },
  })
}

export function usePrefetchAnswerMutation(sessionId: string) {
  return useMutation({
    mutationFn: (payload: PrefetchRequest) => prefetchAnswer(sessionId, payload),
    retry: 0,
  })
}

export function useCancelPrefetchMutation(sessionId: string) {
  return useMutation({
    mutationFn: () => cancelPrefetch(sessionId),
    retry: 0,
  })
}

export function usePreviewNotesMutation(sessionId: string) {
  return useMutation({
    mutationFn: () => previewSessionNotes(sessionId),
    retry: 0,
  })
}

export function useFinishSessionMutation(sessionId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => finishSession(sessionId),
    retry: 0,
    onSuccess: (finished) => {
      queryClient.setQueryData(
        sessionsKeys.detail(sessionId),
        (prev: Parameters<typeof applyFinishedToSession>[0]) =>
          applyFinishedToSession(prev, finished),
      )
      void queryClient.invalidateQueries({ queryKey: sessionsKeys.lists() })
      void queryClient.invalidateQueries({ queryKey: runsKeys.all })
      void queryClient.invalidateQueries({ queryKey: metaKeys.cache() })
    },
  })
}

export function useDiscardSessionMutation(sessionId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => discardSession(sessionId),
    retry: 0,
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: sessionsKeys.detail(sessionId) })
      void queryClient.invalidateQueries({ queryKey: sessionsKeys.lists() })
    },
  })
}

export function useRankRunsMutation() {
  return useMutation({
    mutationFn: (payload: RankRequest) => rankRuns(payload),
    retry: 0,
  })
}

export function useTimerControlMutation(sessionId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: TimerControlRequest) => controlTimer(sessionId, payload),
    retry: 0,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: sessionsKeys.detail(sessionId) })
    },
  })
}

export function useTranscribeMutation(sessionId: string) {
  return useMutation({
    mutationFn: (payload: SttRequest) => transcribeAudio(sessionId, payload),
    retry: 0,
  })
}

export function useReviewFlagMutation(runId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: FlagReviewRequest) => reviewRunFlag(runId, payload),
    retry: 0,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: runsKeys.detail(runId) })
    },
  })
}

export function useDeleteRunMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (runId: string) => deleteRun(runId),
    retry: 0,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: runsKeys.all })
    },
  })
}
