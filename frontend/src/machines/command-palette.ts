import type {
  CommandPaletteEvent,
  CommandPaletteState,
  TransitionOutcome,
} from "../types/machines"

export function createInitialCommandPaletteState(): CommandPaletteState {
  return { status: "closed", query: "", activeIndex: 0 }
}

export function transitionCommandPalette(
  state: CommandPaletteState,
  event: CommandPaletteEvent,
): TransitionOutcome<CommandPaletteState, CommandPaletteEvent> {
  switch (event.type) {
    case "OPEN":
      if (state.status === "open") {
        return { state, accepted: false, reason: "Command palette is already open", event }
      }
      return { state: { status: "open", query: "", activeIndex: 0 }, accepted: true }

    case "CLOSE":
      if (state.status === "closed") {
        return { state, accepted: false, reason: "Command palette is already closed", event }
      }
      return { state: createInitialCommandPaletteState(), accepted: true }

    case "TOGGLE":
      return state.status === "closed"
        ? { state: { status: "open", query: "", activeIndex: 0 }, accepted: true }
        : { state: createInitialCommandPaletteState(), accepted: true }

    case "SET_QUERY":
      if (state.status !== "open") {
        return { state, accepted: false, reason: "Cannot query while palette is closed", event }
      }
      return {
        state: { status: "open", query: event.query, activeIndex: 0 },
        accepted: true,
      }

    case "MOVE_SELECTION": {
      if (state.status !== "open") {
        return { state, accepted: false, reason: "Cannot move selection while closed", event }
      }
      if (event.count <= 0) {
        return { state: { ...state, activeIndex: 0 }, accepted: true }
      }
      const next = (state.activeIndex + event.delta + event.count) % event.count
      return { state: { ...state, activeIndex: next }, accepted: true }
    }

    case "SET_INDEX": {
      if (state.status !== "open") {
        return { state, accepted: false, reason: "Cannot set index while closed", event }
      }
      if (event.count <= 0) {
        return { state: { ...state, activeIndex: 0 }, accepted: true }
      }
      const clamped = Math.max(0, Math.min(event.count - 1, event.index))
      return { state: { ...state, activeIndex: clamped }, accepted: true }
    }
  }
}
