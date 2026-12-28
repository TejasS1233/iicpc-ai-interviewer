import type { RunsFilterEvent, RunsFilterState, TransitionOutcome } from "../types/machines"

export function createInitialRunsFilterState(): RunsFilterState {
  return { verdict: "all", origin: "all", candidate: "all", query: "" }
}

export function transitionRunsFilter(
  state: RunsFilterState,
  event: RunsFilterEvent,
): TransitionOutcome<RunsFilterState, RunsFilterEvent> {
  switch (event.type) {
    case "SET_VERDICT":
      return { state: { ...state, verdict: event.verdict }, accepted: true }
    case "SET_ORIGIN":
      return { state: { ...state, origin: event.origin }, accepted: true }
    case "SET_CANDIDATE":
      return { state: { ...state, candidate: event.candidate }, accepted: true }
    case "SET_QUERY":
      return { state: { ...state, query: event.query }, accepted: true }
    case "RESET":
      return { state: createInitialRunsFilterState(), accepted: true }
  }
}
