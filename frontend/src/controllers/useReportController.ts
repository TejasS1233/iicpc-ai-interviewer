import { useCallback, useReducer } from "react"
import { runBundleDownloadUrl, runFileDownloadUrl } from "../api/runs"
import { createInitialReportViewState, transitionReportView } from "../machines/views"
import { useRunDetailQuery } from "../query/queries"
import type { ReportTabKey } from "../types/domain"
import type { ReportViewEvent } from "../types/machines"

function reportReducer(
  state: ReturnType<typeof createInitialReportViewState>,
  event: ReportViewEvent,
) {
  return transitionReportView(state, event).state
}

export function useReportController(runId: string) {
  const [view, dispatch] = useReducer(reportReducer, undefined, createInitialReportViewState)
  const detailQuery = useRunDetailQuery(runId)

  const selectTab = useCallback((tab: ReportTabKey) => {
    dispatch({ type: "SELECT_TAB", tab })
  }, [])

  const setExportMenuOpen = useCallback((open: boolean) => {
    dispatch({ type: "SET_EXPORT_MENU", open })
  }, [])

  const bundleUrl = useCallback(() => runBundleDownloadUrl(runId), [runId])
  const fileUrl = useCallback((name: string) => runFileDownloadUrl(runId, name), [runId])

  return {
    view,
    dispatch,
    detail: detailQuery.data ?? null,
    isLoading: detailQuery.isPending,
    errorMessage:
      detailQuery.isError && detailQuery.error instanceof Error ? detailQuery.error.message : null,
    retry: () => void detailQuery.refetch(),
    selectTab,
    setExportMenuOpen,
    bundleUrl,
    fileUrl,
  }
}
