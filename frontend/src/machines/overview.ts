import type { OverviewMachineEvent, OverviewMachineState, TransitionOutcome } from "../types/machines"

export function createInitialOverviewState(): OverviewMachineState {
  return { status: "ready", range: "14d" }
}

export function transitionOverview(
  state: OverviewMachineState,
  event: OverviewMachineEvent,
): TransitionOutcome<OverviewMachineState, OverviewMachineEvent> {
  switch (event.type) {
    case "SET_RANGE":
      if (state.range === event.range) {
        return { state, accepted: true }
      }
      return {
        state: { ...state, range: event.range },
        accepted: true,
      }
  }
}
