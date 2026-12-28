import { useCallback, useEffect, useMemo, useReducer, useRef } from "react"
import { normalizeRunsList } from "../lib/runs-selectors"
import { createInitialCompareState, transitionCompare } from "../machines/compare"
import { useRankRunsMutation } from "../query/mutations"
import { useRunsQuery } from "../query/queries"
import type { CompareMachineEvent } from "../types/machines"

function compareReducer(
  state: ReturnType<typeof createInitialCompareState>,
  event: CompareMachineEvent,
) {
  return transitionCompare(state, event).state
}

export function useCompareController() {
  const [state, dispatch] = useReducer(compareReducer, undefined, () => createInitialCompareState([]))
  const stateRef = useRef(state)

  useEffect(() => {
    stateRef.current = state
  }, [state])

  const runsQuery = useRunsQuery()
  const rankMutation = useRankRunsMutation()

  const runs = useMemo(
    () => normalizeRunsList(runsQuery.data?.runs ?? []),
    [runsQuery.data],
  )

  const toggleRun = useCallback((runId: string) => {
    dispatch({ type: "TOGGLE_RUN", runId })
  }, [])

  const selectAll = useCallback(() => {
    dispatch({ type: "SELECT_ALL", runIds: runs.map((r) => r.id) })
  }, [runs])

  const clearSelection = useCallback(() => {
    dispatch({ type: "CLEAR" })
  }, [])

  const resetResult = useCallback(() => {
    dispatch({ type: "RESET_RESULT" })
  }, [])

  const setHelpOpen = useCallback((open: boolean) => {
    dispatch({ type: "SET_HELP_OPEN", open })
  }, [])

  const setDetailRun = useCallback((runId: string | null) => {
    dispatch({ type: "SET_DETAIL_RUN", runId })
  }, [])

  const rankSelected = useCallback(async () => {
    const cur = stateRef.current
    const tid = cur.nextTransitionId
    const check = transitionCompare(cur, { type: "RANK_BEGIN", transitionId: tid })
    if (!check.accepted) return
    dispatch({ type: "RANK_BEGIN", transitionId: tid })
    try {
      const result = await rankMutation.mutateAsync({ runs: [...cur.selectedIds] })
      dispatch({ type: "RANK_SUCCESS", transitionId: tid, result })
    } catch (err) {
      dispatch({
        type: "RANK_FAILURE",
        transitionId: tid,
        message: err instanceof Error ? err.message : "Failed to rank candidates",
      })
    }
  }, [rankMutation])

  return {
    state,
    runs,
    isLoading: runsQuery.isPending,
    errorMessage:
      runsQuery.isError && runsQuery.error instanceof Error ? runsQuery.error.message : null,
    retry: () => void runsQuery.refetch(),
    toggleRun,
    selectAll,
    clearSelection,
    resetResult,
    setHelpOpen,
    setDetailRun,
    rankSelected,
  }
}
