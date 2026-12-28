import { useCallback, useMemo, useReducer } from "react"
import {
  createCitationRequest,
  isRemoteEvidenceKind,
  resolveLocalEvidence,
} from "../lib/citations"
import { buildJobDescriptionCitationContext } from "../lib/job-description"
import {
  createInitialCitationModalState,
  transitionCitationModal,
} from "../machines/citation-modal"
import { useEvidenceQuery } from "../query/queries"
import type { EvidenceRef, RunDetailResponse, SessionDetailResponse } from "../types/api"
import type { CitationModalEvent } from "../types/machines"

function citationReducer(
  state: ReturnType<typeof createInitialCitationModalState>,
  event: CitationModalEvent,
) {
  return transitionCitationModal(state, event).state
}

export function useCitationModalController(
  scope: "run" | "session",
  id: string,
  localSource: RunDetailResponse | SessionDetailResponse | null = null,
) {
  const [state, dispatch] = useReducer(
    citationReducer,
    undefined,
    createInitialCitationModalState,
  )

  const isRemote = state.status === "open" && isRemoteEvidenceKind(state.request.kind)

  const evidenceQuery = useEvidenceQuery(
    scope,
    state.status === "open" ? state.request.id : id,
    isRemote ? state.request.reference : null,
  )

  const localEvidence = useMemo(() => {
    if (state.status !== "open" || isRemote) return null
    return resolveLocalEvidence(state.request, localSource)
  }, [state, isRemote, localSource])

  const jobDescriptionContext = useMemo(() => {
    if (state.status !== "open" || state.request.kind !== "job_description") return null
    return buildJobDescriptionCitationContext(state.request.reference, localSource)
  }, [state, localSource])

  const openCitation = useCallback(
    (reference: EvidenceRef) => {
      dispatch({ type: "OPEN", request: createCitationRequest(scope, id, reference) })
    },
    [scope, id],
  )

  const closeCitation = useCallback(() => dispatch({ type: "CLOSE" }), [])
  const toggleContext = useCallback(() => dispatch({ type: "TOGGLE_CONTEXT" }), [])
  const toggleFullDocument = useCallback(() => dispatch({ type: "TOGGLE_FULL_DOCUMENT" }), [])

  return {
    open: state.status === "open",
    request: state.request,
    showContext: state.showContext,
    showFullDocument: state.showFullDocument,
    jobDescriptionContext,
    evidence: isRemote ? (evidenceQuery.data ?? null) : localEvidence,
    isLoading: isRemote && evidenceQuery.isPending,
    errorMessage:
      isRemote && evidenceQuery.isError && evidenceQuery.error instanceof Error
        ? evidenceQuery.error.message
        : null,
    openCitation,
    closeCitation,
    toggleContext,
    toggleFullDocument,
  }
}
