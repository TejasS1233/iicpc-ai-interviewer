import { useCallback, useMemo, useReducer } from "react"
import { normalizeRunsList, selectOverviewMetrics } from "../lib/runs-selectors"
import { createInitialOverviewState, transitionOverview } from "../machines/overview"
import { useRunsQuery } from "../query/queries"
import type { OverviewRangeKey } from "../types/domain"
import type { OverviewMachineEvent, OverviewRenderState } from "../types/machines"

function overviewReducer(state: ReturnType<typeof createInitialOverviewState>, event: OverviewMachineEvent) {
  return transitionOverview(state, event).state
}

export function useOverviewController() {
  const [machineState, dispatch] = useReducer(overviewReducer, undefined, createInitialOverviewState)
  const runsQuery = useRunsQuery()

  const normalizedRuns = useMemo(
    () => normalizeRunsList(runsQuery.data?.runs ?? []),
    [runsQuery.data],
  )

  const metrics = useMemo(() => {
    if (!runsQuery.data) return null
    return selectOverviewMetrics(normalizedRuns, machineState.range)
  }, [runsQuery.data, normalizedRuns, machineState.range])

  const renderState: OverviewRenderState = useMemo(() => {
    if (runsQuery.isPending) return { kind: "loading" }
    if (runsQuery.isError) {
      return {
        kind: "error",
        message: runsQuery.error instanceof Error ? runsQuery.error.message : "Failed to load interviews",
        retryable: true,
      }
    }
    if (normalizedRuns.length === 0) return { kind: "empty" }
    return { kind: "populated" }
  }, [runsQuery.isPending, runsQuery.isError, runsQuery.error, normalizedRuns.length])

  const setRange = useCallback((range: OverviewRangeKey) => {
    dispatch({ type: "SET_RANGE", range })
  }, [])

  const retry = useCallback(() => {
    void runsQuery.refetch()
  }, [runsQuery])

  return {
    range: machineState.range,
    setRange,
    metrics,
    renderState,
    retry,
    isRefetching: runsQuery.isFetching && !runsQuery.isPending,
  }
}
