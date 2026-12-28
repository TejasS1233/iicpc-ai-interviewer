import type {
  CompareMachineEvent,
  CompareMachineState,
  TransitionOutcome,
} from "../types/machines"

export function createInitialCompareState(selectedIds: readonly string[] = []): CompareMachineState {
  return {
    selectedIds,
    phase: { kind: "selecting" },
    howRankingWorksOpen: false,
    activeDetailRunId: null,
    nextTransitionId: 1,
  }
}

export function transitionCompare(
  state: CompareMachineState,
  event: CompareMachineEvent,
): TransitionOutcome<CompareMachineState, CompareMachineEvent> {
  switch (event.type) {
    case "TOGGLE_RUN": {
      if (state.phase.kind === "ranking") {
        return { state, accepted: false, reason: "Cannot change selection while ranking", event }
      }
      const exists = state.selectedIds.includes(event.runId)
      const selectedIds = exists
        ? state.selectedIds.filter((id) => id !== event.runId)
        : [...state.selectedIds, event.runId]
      return {
        state: { ...state, selectedIds, phase: { kind: "selecting" }, activeDetailRunId: null },
        accepted: true,
      }
    }

    case "SELECT_ALL":
      if (state.phase.kind === "ranking") {
        return { state, accepted: false, reason: "Cannot change selection while ranking", event }
      }
      return {
        state: {
          ...state,
          selectedIds: [...event.runIds],
          phase: { kind: "selecting" },
          activeDetailRunId: null,
        },
        accepted: true,
      }

    case "CLEAR":
      if (state.phase.kind === "ranking") {
        return { state, accepted: false, reason: "Cannot clear selection while ranking", event }
      }
      return {
        state: { ...state, selectedIds: [], phase: { kind: "selecting" }, activeDetailRunId: null },
        accepted: true,
      }

    case "RANK_BEGIN":
      if (state.phase.kind === "ranking") {
        return { state, accepted: false, reason: "Ranking already in progress", event }
      }
      if (state.selectedIds.length === 0) {
        return { state, accepted: false, reason: "Select at least one run to rank", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "ranking", transitionId: event.transitionId },
          activeDetailRunId: null,
          nextTransitionId: Math.max(state.nextTransitionId, event.transitionId + 1),
        },
        accepted: true,
      }

    case "RANK_SUCCESS":
      if (state.phase.kind !== "ranking" || state.phase.transitionId !== event.transitionId) {
        return { state, accepted: false, reason: "Stale ranking completion ignored", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "ranked", result: event.result },
          activeDetailRunId: null,
        },
        accepted: true,
      }

    case "RANK_FAILURE":
      if (state.phase.kind !== "ranking" || state.phase.transitionId !== event.transitionId) {
        return { state, accepted: false, reason: "Stale ranking failure ignored", event }
      }
      return {
        state: { ...state, phase: { kind: "error", message: event.message } },
        accepted: true,
      }

    case "RESET_RESULT":
      return {
        state: { ...state, phase: { kind: "selecting" }, activeDetailRunId: null },
        accepted: true,
      }

    case "SET_HELP_OPEN":
      return {
        state: { ...state, howRankingWorksOpen: event.open },
        accepted: true,
      }

    case "SET_DETAIL_RUN":
      return {
        state: { ...state, activeDetailRunId: event.runId },
        accepted: true,
      }
  }
}
