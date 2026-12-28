import type { ThemeMachineEvent, ThemeMachineState, TransitionOutcome } from "../types/machines"
import type { ThemeMode } from "../types/domain"

export function createInitialThemeState(mode: ThemeMode = "dark"): ThemeMachineState {
  return { mode }
}

export function transitionTheme(
  state: ThemeMachineState,
  event: ThemeMachineEvent,
): TransitionOutcome<ThemeMachineState, ThemeMachineEvent> {
  switch (event.type) {
    case "TOGGLE":
      return {
        state: { mode: state.mode === "dark" ? "light" : "dark" },
        accepted: true,
      }
    case "SET":
      return {
        state: { mode: event.mode },
        accepted: true,
      }
  }
}
