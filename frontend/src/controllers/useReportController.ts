import { useCallback, useReducer, useState } from "react"
import { useNavigate } from "react-router-dom"
import { runBundleDownloadUrl, runFileDownloadUrl, runSnapshotUrl } from "../api/runs"
import { createInitialReportViewState, transitionReportView } from "../machines/views"
import { useDeleteRunMutation, useReviewFlagMutation } from "../query/mutations"
import { useRunDetailQuery } from "../query/queries"
import type { FlagReviewRequest, IntegrityFlagReviewDto } from "../types/api"
import type { ReportTabKey } from "../types/domain"
import type { ReportViewEvent } from "../types/machines"

function reportReducer(
  state: ReturnType<typeof createInitialReportViewState>,
  event: ReportViewEvent,
) {
  return transitionReportView(state, event).state
}

export function useReportController(runId: string) {
  const navigate = useNavigate()
  const [view, dispatch] = useReducer(reportReducer, undefined, createInitialReportViewState)
  const [notice, setNotice] = useState<string | null>(null)
  const [busyFlag, setBusyFlag] = useState<string | null>(null)
  const [deleting, setDeleting] = useState(false)
  const detailQuery = useRunDetailQuery(runId)
  const reviewMutation = useReviewFlagMutation(runId)
  const deleteMutation = useDeleteRunMutation()

  const selectTab = useCallback((tab: ReportTabKey) => {
    dispatch({ type: "SELECT_TAB", tab })
  }, [])

  const setExportMenuOpen = useCallback((open: boolean) => {
    dispatch({ type: "SET_EXPORT_MENU", open })
  }, [])

  const bundleUrl = useCallback(() => runBundleDownloadUrl(runId), [runId])
  const fileUrl = useCallback((name: string) => runFileDownloadUrl(runId, name), [runId])
  const snapshotUrl = useCallback((name: string) => runSnapshotUrl(runId, name), [runId])

  const reviewFlag = useCallback(
    async (flagId: string, payload: Omit<FlagReviewRequest, "flag_id">): Promise<IntegrityFlagReviewDto | null> => {
      setBusyFlag(flagId)
      setNotice(null)
      try {
        const reply = await reviewMutation.mutateAsync({ flag_id: flagId, ...payload })
        await detailQuery.refetch()
        return reply.review
      } catch (err) {
        setNotice(err instanceof Error ? err.message : "Could not save the review note.")
        return null
      } finally {
        setBusyFlag(null)
      }
    },
    [reviewMutation, detailQuery],
  )

  const deleteThisRun = useCallback(async () => {
    setDeleting(true)
    setNotice(null)
    try {
      await deleteMutation.mutateAsync(runId)
      navigate("/runs")
      return true
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Could not delete this run.")
      setDeleting(false)
      return false
    }
  }, [deleteMutation, navigate, runId])

  return {
    view,
    dispatch,
    detail: detailQuery.data ?? null,
    isLoading: detailQuery.isPending,
    errorMessage:
      detailQuery.isError && detailQuery.error instanceof Error ? detailQuery.error.message : null,
    notice,
    dismissNotice: () => setNotice(null),
    busyFlag,
    deleting,
    reviewFlag,
    deleteThisRun,
    retry: () => void detailQuery.refetch(),
    selectTab,
    setExportMenuOpen,
    bundleUrl,
    fileUrl,
    snapshotUrl,
  }
}
