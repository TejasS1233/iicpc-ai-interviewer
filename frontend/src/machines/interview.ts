import type {
  InterviewMachineEvent,
  InterviewMachineState,
  TransitionOutcome,
} from "../types/machines"

export function createInitialInterviewState(sessionId: string): InterviewMachineState {
  return {
    sessionId,
    activeSessionId: sessionId,
    phase: { kind: "brief" },
    questionDraft: "",
    answerDraft: "",
    answerRevision: 0,
    prefetch: { kind: "idle" },
    endConfirmOpen: false,
    errorMessage: null,
    nextTransitionId: 1,
  }
}

function isFlightPhase(state: InterviewMachineState): boolean {
  return (
    state.phase.kind === "suggesting" ||
    state.phase.kind === "asking" ||
    state.phase.kind === "recording" ||
    state.phase.kind === "finishing" ||
    state.phase.kind === "discarding"
  )
}

function matchesTransition(
  state: InterviewMachineState,
  expectedKind: "suggesting" | "asking" | "recording" | "finishing" | "discarding",
  transitionId: number,
  sessionId: string,
): boolean {
  return (
    state.activeSessionId === sessionId &&
    state.phase.kind === expectedKind &&
    state.phase.transitionId === transitionId
  )
}

export function transitionInterview(
  state: InterviewMachineState,
  event: InterviewMachineEvent,
): TransitionOutcome<InterviewMachineState, InterviewMachineEvent> {
  switch (event.type) {
    case "SYNC_SESSION": {
      const s = event.session
      if (s.status === "finished") {
        const result = {
          run_id: s.run_id ?? "",
          status: s.status,
          report: s.report,
          notes: s.notes,
        }
        return {
          state: {
            ...createInitialInterviewState(s.id),
            nextTransitionId: state.nextTransitionId,
            phase: { kind: "finished", result },
          },
          accepted: true,
        }
      }
      if (state.activeSessionId !== s.id) {
        // Switching sessions invalidates prior drafts, prefetch, and in-flight IDs.
        const nextBase = createInitialInterviewState(s.id)
        const nextQuestion = s.question ?? s.suggestion?.question ?? ""
        const phase = s.question
          ? ({ kind: "answering" } as const)
          : s.suggestion?.question
            ? ({ kind: "question_ready" } as const)
            : ({ kind: "brief" } as const)
        return {
          state: { ...nextBase, phase, questionDraft: nextQuestion },
          accepted: true,
        }
      }
      if (isFlightPhase(state) || state.phase.kind === "finished" || state.phase.kind === "discarded") {
        return { state, accepted: true }
      }
      if (!s.question && state.phase.kind === "answering") {
        return {
          state: {
            ...state,
            phase: { kind: "brief" },
            questionDraft: "",
            answerDraft: "",
            prefetch: { kind: "idle" },
          },
          accepted: true,
        }
      }
      const limitReached = s.turns.length >= (s.max_questions || 10)
      if (!s.question && limitReached) {
        if (state.phase.kind === "question_ready" || state.questionDraft !== "") {
          return {
            state: {
              ...state,
              phase: { kind: "brief" },
              questionDraft: "",
            },
            accepted: true,
          }
        }
        return { state, accepted: true }
      }
      if (s.question && state.phase.kind !== "answering") {
        return {
          state: {
            ...state,
            phase: { kind: "answering" },
            questionDraft: s.question,
          },
          accepted: true,
        }
      }
      if (!s.question && s.suggestion?.question && state.phase.kind === "brief") {
        return {
          state: {
            ...state,
            phase: { kind: "question_ready" },
            questionDraft: s.suggestion.question,
          },
          accepted: true,
        }
      }
      return { state, accepted: true }
    }

    case "NAVIGATE_AWAY":
      // Bump transition IDs so any in-flight responses returning after navigation are ignored.
      return {
        state: {
          ...state,
          activeSessionId: "",
          prefetch: { kind: "cancelled" },
          endConfirmOpen: false,
          nextTransitionId: state.nextTransitionId + 1,
        },
        accepted: true,
      }

    case "SET_QUESTION_DRAFT":
      if (isFlightPhase(state)) {
        return { state, accepted: false, reason: "Cannot edit question while busy", event }
      }
      return {
        state: { ...state, questionDraft: event.value },
        accepted: true,
      }

    case "SET_ANSWER_DRAFT":
      if (isFlightPhase(state)) {
        return { state, accepted: false, reason: "Cannot edit answer while submitting", event }
      }
      return {
        state: {
          ...state,
          answerDraft: event.value,
          answerRevision: state.answerRevision + 1,
          // Editing invalidates any running or completed prefetch for the previous draft snapshot.
          prefetch:
            state.prefetch.kind === "running" || state.prefetch.kind === "completed"
              ? { kind: "cancelled" }
              : state.prefetch,
        },
        accepted: true,
      }

    case "SUGGEST_BEGIN":
      if (isFlightPhase(state) || state.phase.kind === "finished" || state.phase.kind === "discarded") {
        return { state, accepted: false, reason: "Interview is busy or closed", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "suggesting", transitionId: event.transitionId },
          errorMessage: null,
          nextTransitionId: Math.max(state.nextTransitionId, event.transitionId + 1),
        },
        accepted: true,
      }

    case "SUGGEST_SUCCESS":
      if (!matchesTransition(state, "suggesting", event.transitionId, event.sessionId)) {
        return { state, accepted: false, reason: "Stale suggest completion ignored", event }
      }
      if (!event.question.trim()) {
        return {
          state: {
            ...state,
            phase: { kind: "brief" },
            questionDraft: "",
            errorMessage: event.reason || "No more questions.",
          },
          accepted: true,
        }
      }
      return {
        state: {
          ...state,
          phase: { kind: "question_ready" },
          questionDraft: event.question,
          errorMessage: null,
        },
        accepted: true,
      }

    case "ASK_BEGIN":
      if (isFlightPhase(state) || state.phase.kind === "finished" || state.phase.kind === "discarded") {
        return { state, accepted: false, reason: "Interview is busy or closed", event }
      }
      if (!state.questionDraft.trim()) {
        return { state, accepted: false, reason: "Question cannot be empty", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "asking", transitionId: event.transitionId },
          errorMessage: null,
          nextTransitionId: Math.max(state.nextTransitionId, event.transitionId + 1),
        },
        accepted: true,
      }

    case "ASK_SUCCESS":
      if (!matchesTransition(state, "asking", event.transitionId, event.sessionId)) {
        return { state, accepted: false, reason: "Stale ask completion ignored", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "answering" },
          answerDraft: "",
          prefetch: { kind: "idle" },
          errorMessage: null,
        },
        accepted: true,
      }

    case "RECORD_BEGIN":
      if (isFlightPhase(state) || state.phase.kind === "finished" || state.phase.kind === "discarded") {
        return { state, accepted: false, reason: "Cannot double-submit answer while busy", event }
      }
      if (!state.answerDraft.trim() && !event.allowEmpty) {
        return { state, accepted: false, reason: "Answer cannot be empty", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "recording", transitionId: event.transitionId },
          errorMessage: null,
          nextTransitionId: Math.max(state.nextTransitionId, event.transitionId + 1),
        },
        accepted: true,
      }

    case "RECORD_SUCCESS":
      if (!matchesTransition(state, "recording", event.transitionId, event.sessionId)) {
        return { state, accepted: false, reason: "Stale record completion ignored", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "brief" },
          questionDraft: "",
          answerDraft: "",
          prefetch: { kind: "idle" },
          errorMessage: null,
        },
        accepted: true,
      }

    case "PREFETCH_BEGIN":
      if (state.phase.kind !== "answering" || !event.answerSnapshot.trim()) {
        return { state, accepted: false, reason: "Prefetch only allowed while answering", event }
      }
      return {
        state: {
          ...state,
          prefetch: {
            kind: "running",
            transitionId: event.transitionId,
            answerSnapshot: event.answerSnapshot,
          },
          nextTransitionId: Math.max(state.nextTransitionId, event.transitionId + 1),
        },
        accepted: true,
      }

    case "PREFETCH_SUCCESS":
      if (
        state.activeSessionId !== event.sessionId ||
        state.prefetch.kind !== "running" ||
        state.prefetch.transitionId !== event.transitionId ||
        state.prefetch.answerSnapshot !== event.answerSnapshot ||
        state.answerDraft !== event.answerSnapshot
      ) {
        return { state, accepted: false, reason: "Stale prefetch completion ignored", event }
      }
      return {
        state: {
          ...state,
          prefetch: {
            kind: "completed",
            transitionId: event.transitionId,
            answerSnapshot: event.answerSnapshot,
          },
        },
        accepted: true,
      }

    case "PREFETCH_FAILURE":
      if (
        state.activeSessionId !== event.sessionId ||
        state.prefetch.kind !== "running" ||
        state.prefetch.transitionId !== event.transitionId
      ) {
        return { state, accepted: false, reason: "Stale prefetch failure ignored", event }
      }
      return {
        state: {
          ...state,
          prefetch: { kind: "failed", message: event.message },
        },
        accepted: true,
      }

    case "PREFETCH_CANCEL":
      return {
        state: {
          ...state,
          prefetch: { kind: "cancelled" },
          nextTransitionId: state.nextTransitionId + 1,
        },
        accepted: true,
      }

    case "OPEN_END_CONFIRM":
      if (isFlightPhase(state) || state.phase.kind === "finished" || state.phase.kind === "discarded") {
        return { state, accepted: false, reason: "Cannot open end dialog right now", event }
      }
      return { state: { ...state, endConfirmOpen: true }, accepted: true }

    case "CLOSE_END_CONFIRM":
      return { state: { ...state, endConfirmOpen: false }, accepted: true }

    case "FINISH_BEGIN":
      if (isFlightPhase(state) || state.phase.kind === "finished" || state.phase.kind === "discarded") {
        return { state, accepted: false, reason: "Cannot finish interview twice or while busy", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "finishing", transitionId: event.transitionId },
          endConfirmOpen: false,
          errorMessage: null,
          nextTransitionId: Math.max(state.nextTransitionId, event.transitionId + 1),
        },
        accepted: true,
      }

    case "FINISH_SUCCESS":
      if (!matchesTransition(state, "finishing", event.transitionId, event.sessionId)) {
        return { state, accepted: false, reason: "Stale finish completion ignored", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "finished", result: event.result },
          prefetch: { kind: "idle" },
          errorMessage: null,
        },
        accepted: true,
      }

    case "DISCARD_BEGIN":
      if (isFlightPhase(state) || state.phase.kind === "finished" || state.phase.kind === "discarded") {
        return { state, accepted: false, reason: "Cannot discard interview right now", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "discarding", transitionId: event.transitionId },
          endConfirmOpen: false,
          errorMessage: null,
          nextTransitionId: Math.max(state.nextTransitionId, event.transitionId + 1),
        },
        accepted: true,
      }

    case "DISCARD_SUCCESS":
      if (!matchesTransition(state, "discarding", event.transitionId, event.sessionId)) {
        return { state, accepted: false, reason: "Stale discard completion ignored", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "discarded" },
          prefetch: { kind: "idle" },
          errorMessage: null,
        },
        accepted: true,
      }

    case "ASYNC_FAILURE":
      if (
        state.activeSessionId !== event.sessionId ||
        !isFlightPhase(state) ||
        !("transitionId" in state.phase) ||
        state.phase.transitionId !== event.transitionId
      ) {
        return { state, accepted: false, reason: "Stale interview failure ignored", event }
      }
      return {
        state: {
          ...state,
          phase:
            state.phase.kind === "recording"
              ? { kind: "answering" }
              : state.phase.kind === "asking"
                ? { kind: "question_ready" }
                : { kind: "brief" },
          errorMessage: event.message,
        },
        accepted: true,
      }

    case "DISMISS_ERROR":
      return { state: { ...state, errorMessage: null }, accepted: true }
  }
}
