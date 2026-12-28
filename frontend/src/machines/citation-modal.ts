import type {
  CitationModalEvent,
  CitationModalState,
  TransitionOutcome,
} from "../types/machines"

export function createInitialCitationModalState(): CitationModalState {
  return { status: "closed", request: null, showContext: true, showFullDocument: false }
}

export function transitionCitationModal(
  state: CitationModalState,
  event: CitationModalEvent,
): TransitionOutcome<CitationModalState, CitationModalEvent> {
  switch (event.type) {
    case "OPEN":
      return {
        state: {
          status: "open",
          request: event.request,
          showContext: true,
          showFullDocument: false,
        },
        accepted: true,
      }
    case "CLOSE":
      if (state.status === "closed") {
        return { state, accepted: false, reason: "Citation modal is already closed", event }
      }
      return {
        state: createInitialCitationModalState(),
        accepted: true,
      }
    case "TOGGLE_CONTEXT":
      if (state.status !== "open") {
        return { state, accepted: false, reason: "Citation modal is closed", event }
      }
      return {
        state: { ...state, showContext: !state.showContext },
        accepted: true,
      }
    case "TOGGLE_FULL_DOCUMENT":
      if (state.status !== "open") {
        return { state, accepted: false, reason: "Citation modal is closed", event }
      }
      return {
        state: { ...state, showFullDocument: !state.showFullDocument },
        accepted: true,
      }
  }
}
