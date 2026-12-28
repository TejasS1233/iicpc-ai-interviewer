import type {
  ReportViewEvent,
  ReportViewState,
  SettingsViewEvent,
  SettingsViewState,
  TransitionOutcome,
} from "../types/machines"

export function createInitialReportViewState(): ReportViewState {
  return { activeTab: "overview", exportMenuOpen: false, claimId: null, turn: null, section: "Scoring rules", rule: null }
}

export function transitionReportView(
  state: ReportViewState,
  event: ReportViewEvent,
): TransitionOutcome<ReportViewState, ReportViewEvent> {
  switch (event.type) {
    case "SELECT_CLAIM":
      return { state: { ...state, activeTab: "evidence", claimId: event.id, exportMenuOpen: false }, accepted: true }
    case "SELECT_TURN":
      return { state: { ...state, activeTab: "transcript", turn: event.number, exportMenuOpen: false }, accepted: true }
    case "SELECT_SECTION":
      return { state: { ...state, section: event.section, rule: null }, accepted: true }
    case "TOGGLE_RULE":
      return { state: { ...state, rule: state.rule === event.index ? null : event.index }, accepted: true }
    case "SELECT_TAB":
      return {
        state: { ...state, activeTab: event.tab, exportMenuOpen: false },
        accepted: true,
      }
    case "SET_EXPORT_MENU":
      return {
        state: { ...state, exportMenuOpen: event.open },
        accepted: true,
      }
  }
}

export function createInitialSettingsViewState(): SettingsViewState {
  return { section: "workspace" }
}

export function transitionSettingsView(
  _state: SettingsViewState,
  event: SettingsViewEvent,
): TransitionOutcome<SettingsViewState, SettingsViewEvent> {
  switch (event.type) {
    case "SELECT_SECTION":
      return { state: { section: event.section }, accepted: true }
  }
}
