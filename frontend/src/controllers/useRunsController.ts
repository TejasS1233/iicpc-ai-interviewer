import { useCallback, useMemo, useReducer } from "react"
import {
  countRunsByVerdict,
  extractUniqueCandidates,
  filterRuns,
  normalizeRunsList,
} from "../lib/runs-selectors"
import { createInitialRunsFilterState, transitionRunsFilter } from "../machines/runs-filter"
import { useRunsQuery } from "../query/queries"
import type { RunsFilterOrigin, RunsFilterVerdict } from "../types/domain"
import type { RunsFilterEvent } from "../types/machines"

function runsFilterReducer(
  state: ReturnType<typeof createInitialRunsFilterState>,
  event: RunsFilterEvent,
) {
  return transitionRunsFilter(state, event).state
}

export function useRunsController() {
  const [filter, dispatch] = useReducer(runsFilterReducer, undefined, createInitialRunsFilterState)
  const runsQuery = useRunsQuery()

  const allRuns = useMemo(
    () => normalizeRunsList(runsQuery.data?.runs ?? []),
    [runsQuery.data],
  )

  const filteredRuns = useMemo(() => filterRuns(allRuns, filter), [allRuns, filter])
  const counts = useMemo(() => countRunsByVerdict(allRuns), [allRuns])
  const candidates = useMemo(() => extractUniqueCandidates(allRuns), [allRuns])

  const setVerdict = useCallback((verdict: RunsFilterVerdict) => {
    dispatch({ type: "SET_VERDICT", verdict })
  }, [])
  const setOrigin = useCallback((origin: RunsFilterOrigin) => {
    dispatch({ type: "SET_ORIGIN", origin })
  }, [])
  const setCandidate = useCallback((candidate: string) => {
    dispatch({ type: "SET_CANDIDATE", candidate })
  }, [])
  const setQuery = useCallback((query: string) => {
    dispatch({ type: "SET_QUERY", query })
  }, [])
  const resetFilters = useCallback(() => {
    dispatch({ type: "RESET" })
  }, [])

  return {
    filter,
    allRuns,
    filteredRuns,
    counts,
    candidates,
    isLoading: runsQuery.isPending,
    errorMessage:
      runsQuery.isError && runsQuery.error instanceof Error ? runsQuery.error.message : null,
    retry: () => void runsQuery.refetch(),
    setVerdict,
    setOrigin,
    setCandidate,
    setQuery,
    resetFilters,
  }
}
