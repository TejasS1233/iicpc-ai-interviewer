import { useCallback, useReducer } from "react"
import { createInitialSettingsViewState, transitionSettingsView } from "../machines/views"
import { useCacheStatsQuery, useMetaQuery, useRunsQuery } from "../query/queries"
import type { SettingsSectionKey } from "../types/domain"
import type { SettingsViewEvent } from "../types/machines"

function settingsReducer(
  state: ReturnType<typeof createInitialSettingsViewState>,
  event: SettingsViewEvent,
) {
  return transitionSettingsView(state, event).state
}

export function useSettingsController() {
  const [view, dispatch] = useReducer(
    settingsReducer,
    undefined,
    createInitialSettingsViewState,
  )
  const metaQuery = useMetaQuery()
  const runsQuery = useRunsQuery()
  const cacheQuery = useCacheStatsQuery()

  const selectSection = useCallback((section: SettingsSectionKey) => {
    dispatch({ type: "SELECT_SECTION", section })
  }, [])

  return {
    section: view.section,
    selectSection,
    meta: metaQuery.data ?? null,
    cacheStats: cacheQuery.data ?? metaQuery.data?.cache ?? null,
    runsCount: runsQuery.data?.runs.length ?? 0,
    isLoading: metaQuery.isPending,
    errorMessage:
      metaQuery.isError && metaQuery.error instanceof Error ? metaQuery.error.message : null,
    retry: () => {
      void metaQuery.refetch()
      void cacheQuery.refetch()
    },
  }
}
